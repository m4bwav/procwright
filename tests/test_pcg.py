# Harvest id infinigen-scatter (https://arxiv.org/abs/2306.09310): scatter layer test, 2026-12-19.
import contextlib, hashlib, io, json, math, os, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
SK = os.path.join(HERE, "..", "skills", "procwright")
sys.path.insert(0, os.path.join(SK, "scripts"))
import pcg  # noqa: E402


def h(g):
    return hashlib.sha256("\n".join(g).encode()).hexdigest()[:16]


class TestSeeds(unittest.TestCase):
    def test_seed_stable(self):
        self.assertEqual(pcg.seed_int("world", 3, 4), 8858946636320588748)

    def test_rng_golden(self):
        r = pcg.Rng("golden")
        self.assertEqual([r.below(100) for _ in range(5)], [89, 13, 39, 4, 52])

    def test_below_range(self):
        r = pcg.Rng(1)
        self.assertTrue(all(0 <= r.below(7) < 7 for _ in range(1000)))

    def test_coordinate_hash_order_free(self):
        a = [pcg.hash2("s", x, y) for x in range(5) for y in range(5)]
        b = [pcg.hash2("s", x, y) for x in range(5) for y in range(5)]
        self.assertEqual(a, b)




class TestGrids(unittest.TestCase):
    def test_cave_connected_all_seeds(self):
        for s in range(1, 21):
            m = pcg.grid_metrics(pcg.cave(s, 40, 20))
            self.assertLessEqual(m["regions"], 1, s)

    def test_bsp_connected(self):
        for s in range(1, 21):
            self.assertEqual(pcg.grid_metrics(pcg.bsp(s, 50, 24))["regions"], 1, s)

    def test_walk_connected(self):
        for s in range(1, 11):
            self.assertEqual(pcg.grid_metrics(pcg.walk(s, 40, 20))["regions"], 1, s)

    def test_maze_is_perfect(self):
        for s in range(1, 11):
            g = pcg.maze(s, 41, 21)
            floor = [(x, y) for y, r in enumerate(g) for x, c in enumerate(r) if c == pcg.FLOOR]
            fs = set(floor)
            edges = sum((x + 1, y) in fs for x, y in floor) + sum((x, y + 1) in fs for x, y in floor)
            self.assertEqual(pcg.grid_metrics(g)["regions"], 1, s)
            self.assertEqual(edges, len(floor) - 1, s)  # spanning tree: no loops
            self.assertEqual(len(floor), 20 * 10 * 2 - 1, s)
        self.assertEqual(h(pcg.maze(3, 41, 21)), h(pcg.maze(3, 41, 21)))
        self.assertNotEqual(h(pcg.maze(3, 41, 21)), h(pcg.maze(4, 41, 21)))

    def test_loot_modes(self):
        table = {"sword": 1, "potion": 3, "gold": 6}
        bag = pcg.loot(5, table, 100, "bag")
        self.assertEqual([bag.count(k) for k in table], [10, 30, 60])  # exact per full bag
        self.assertNotEqual(bag[:10], sorted(bag[:10]))  # the bag is shuffled
        roll = pcg.loot(5, table, 2000, "roll")
        self.assertTrue(150 < roll.count("sword") < 250)
        self.assertEqual(pcg.loot(5, table, 50, "roll"), pcg.loot(5, table, 50, "roll"))
        c = pcg.prd_c(0.25)
        self.assertTrue(0.08 < c < 0.09)  # known PRD constant for 25% is about 0.0847
        prd = pcg.loot(7, {"crit": 1, "miss": 3}, 4000, "prd")
        self.assertTrue(0.23 < prd.count("crit") / 4000.0 < 0.27)
        st = pcg.loot_stats(prd, ["crit", "miss"])
        self.assertLessEqual(st["longest_drought"]["crit"], int(1 / c) + 1)

    def test_affix_rules_and_determinism(self):
        import hashlib
        sp = json.load(open(os.path.join(SK, "examples", "affixes.json"), encoding="utf-8"))
        names = list(sp["rarities"])
        by = {a["name"]: a for a in sp["affixes"]}
        items = pcg.affixes(3, sp, 600)
        st = pcg.affix_stats(items)
        self.assertEqual((st["group_clashes"], st["over_budget"]), (0, 0))
        self.assertEqual(set(st["rarity"]), set(names))  # every tier shows up in 600 rolls
        for it in items:
            kinds = [a["kind"] for a in it["affixes"]]
            self.assertLessEqual(kinds.count("prefix"), 3)
            self.assertLessEqual(kinds.count("suffix"), 3)
            for a in it["affixes"]:
                src = by[a["name"]]
                self.assertTrue(src["min"] <= a["value"] <= src["max"])
                if "min_rarity" in src:
                    self.assertGreaterEqual(names.index(it["rarity"]), names.index(src["min_rarity"]))
        self.assertEqual(pcg.affixes(3, sp, 10), items[:10])  # item k independent of n
        self.assertNotEqual(pcg.affixes(4, sp, 10), items[:10])
        golden = hashlib.sha256(json.dumps(pcg.affixes(7, sp, 50), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "fb8eab21170bb564")

    def test_rhythm_euclid_and_melody_rules(self):
        self.assertEqual(pcg.euclid(3, 8), "x..x..x.")
        self.assertEqual(pcg.euclid(5, 8), "x.xx.xx.")
        self.assertEqual(pcg.euclid(7, 16), "x..x.x.x..x.x.x.")
        self.assertEqual(pcg.euclid(3, 8, 1), "..x..x.x")
        for n in range(1, 25):
            for k in range(0, n + 1):
                e = pcg.euclid(k, n)
                self.assertEqual(e.count("x"), k)
                on = [i for i, c in enumerate(e) if c == "x"]
                gaps = [(on[(i + 1) % k] - on[i]) % n or n for i in range(k)] if k else []
                if gaps:
                    self.assertLessEqual(max(gaps) - min(gaps), 1)  # maximally even
        for sd in range(1, 41):
            for sc in ("major", "minor", "pentatonic", "blues"):
                r = pcg.rhythm(sd, scale=sc, bars=4)
                st = pcg.rhythm_stats(r, 55, 79)
                self.assertEqual((st["out_of_range"], st["out_of_scale"]), (0, 0))
                self.assertTrue(st["ends_on_tonic"])
                self.assertEqual(sum(n["dur"] for n in r["notes"]), 64 - r["notes"][0]["step"])
        self.assertEqual(pcg.rhythm(5), pcg.rhythm(5))
        self.assertNotEqual(pcg.rhythm(5)["notes"], pcg.rhythm(6)["notes"])
        golden = hashlib.sha256(json.dumps(pcg.rhythm(7, bars=4), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "4fa6103f5aad78ac")

    def test_chords_harmony_and_voice_leading(self):
        rules = ("parallels", "crossings", "spacing", "out_of_range", "doubled_leading", "doubled_third",
                 "retrogressions", "illegal_moves")
        for cad in sorted(pcg.CADENCES):
            for minor in (False, True):
                for sd in range(1, 31):
                    r = pcg.chords(sd, length=8, key="D", minor=minor, cadence=cad)
                    st = pcg.chords_stats(r)
                    self.assertEqual([st[k] for k in rules], [0] * len(rules), (cad, minor, sd))
                    self.assertTrue(st["starts_on_tonic"])
                    tail = [c for c in pcg.CADENCES[cad] if c is not None]
                    self.assertEqual(r["degrees"][-len(tail):], tail)
                    self.assertEqual(len(r["chords"]), 8)
        self.assertEqual(pcg.parallel_count((67, 64, 60, 48), (69, 65, 62, 50)), 3)  # C->Dm all up: S-B 5th, T-B 8ve, S-T 5th
        self.assertEqual(pcg.parallel_count((72, 64, 55, 48), (71, 62, 55, 43)), 0)
        self.assertEqual(pcg.chord_label(6, False), "viio")
        self.assertEqual(pcg.chord_label(4, True), "V")
        self.assertEqual(pcg.chords(5), pcg.chords(5))
        self.assertGreater(len({tuple(pcg.chords(sd)["roman"]) for sd in range(1, 41)}), 20)
        golden = hashlib.sha256(json.dumps(pcg.chords(7), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "6eb01396639d8942")
        with self.assertRaises(ValueError):
            pcg.chords(1, cadence="nope")

    def test_quest_grammar_rules(self):
        for d in (0, 1, 3, 6):
            for sd in range(1, 121):
                q = pcg.quest(sd, d)
                st = pcg.quest_stats(q)
                self.assertEqual(st["non_atomic"], 0)
                self.assertTrue(st["completable"], (sd, d))
                self.assertTrue(st["within_bound"], (sd, d))
        for m in pcg.QUEST_STRATEGIES:
            self.assertEqual(pcg.quest(3, 2, m)["motivation"], m)
        for rules in pcg.QUEST_RULES.values():  # base rule closes every branch
            self.assertTrue(all(a in pcg.QUEST_ATOMIC for a in rules[0]))
        bad = {"motivation": "x", "strategy": "x", "depth_bound": 1,
               "tree": [{"action": "give", "target": "t"}, {"action": "report", "target": "t"}]}
        self.assertEqual(pcg.quest_stats(bad)["blocked"], 2)
        self.assertGreater(max(pcg.quest_stats(pcg.quest(s, 6))["actions"] for s in range(1, 60)), 20)
        self.assertEqual(pcg.quest(5), pcg.quest(5))
        golden = hashlib.sha256(json.dumps(pcg.quest(7, 4), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "93d966429948e758")
        for extra in (["--motivation", "nope"], ["--depth", "9"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "quest"] + extra,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, extra)
            self.assertIn("quest:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_creature_sockets_symmetry_budget(self):
        for sd in range(1, 41):
            for budget in (4, 8, 14, 30):
                c = pcg.creature(sd, budget=budget)
                st = pcg.creature_stats(c)
                for k in ("open_sockets", "bad_fit", "asymmetric", "over_budget", "clashes"):
                    self.assertEqual(st[k], 0, (sd, budget, k))
                self.assertEqual(st["cost"], c["cost"])
        self.assertEqual(pcg.creature(5), pcg.creature(5))
        shapes = {pcg.creature_stats(pcg.creature(sd))["shape"] for sd in range(1, 31)}
        self.assertGreater(len(shapes), 20)
        lib = json.loads(json.dumps(pcg.CREATURE_PARTS))
        for n in [n for n, p in lib["parts"].items() if p.get("cap")]:
            del lib["parts"][n]
        opens = sum(pcg.creature_stats(pcg.creature(sd, lib, budget=4), lib)["open_sockets"] for sd in range(1, 6))
        self.assertGreater(opens, 0)  # the check catches a socket left open
        golden = hashlib.sha256(json.dumps(pcg.creature(7), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "efb5a1791fd0444b")
        for extra in (["--budget", "1"], ["--parts", "no_such.json"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "creature"] + extra,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, extra)
            self.assertIn("creature:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_galaxy_rules_and_part_equals_whole(self):
        for sd in range(1, 9):
            for arms in (1, 2, 4):
                g = pcg.galaxy(sd, 200, arms)
                st = pcg.galaxy_stats(g)
                for k in ("bad_ratio", "bad_order", "bad_kind", "bad_habitable"):
                    self.assertEqual(st[k], 0, (sd, arms, k))
                self.assertGreater(st["arm_fraction"], 0.5)  # a uniform disc scores 0.25
                s = g["stars"][sd * 7]
                self.assertEqual(pcg.star_system(sd, s["id"], s["mass"]), s["system"])
        self.assertEqual(pcg.galaxy(5, 50), pcg.galaxy(5, 50))
        sun = pcg.star_system(1, 0, 1.0)
        self.assertEqual((sun["frost_line"], sun["hz"]), (2.7, [0.95, 1.37]))
        golden = hashlib.sha256(json.dumps(pcg.galaxy(7, 60, 3), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "fac4bb4dff628aeb")
        for extra in (["--arms", "9"], ["--system", "999", "--stars", "5"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "galaxy"] + extra,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, extra)
            self.assertIn("galaxy:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_street_lots_floorplans_in_lot_doors_on_street(self):
        import copy
        for sd in (1, 2, 5):
            g = pcg.streets(sd, 300)
            L = pcg.street_lots(g, sd)
            st = pcg.lots_stats(g, L)
            self.assertGreater(st["lots"], 50)
            self.assertEqual(st["rule_breaks"], 0, st)
            self.assertEqual(L, pcg.street_lots(g, sd))
        bad = copy.deepcopy(L)
        bad["lots"][0]["grid"] = [r[::-1] for r in bad["lots"][0]["grid"][::-1]]  # entrance to the back
        self.assertGreater(pcg.lots_stats(g, bad)["doors_off_street"], 0)
        bad = copy.deepcopy(L)
        bad["lots"][1]["origin"] = list(bad["lots"][0]["origin"])
        bad["lots"][1]["dir"], bad["lots"][1]["normal"] = bad["lots"][0]["dir"], bad["lots"][0]["normal"]
        bad["lots"][1]["corners"] = bad["lots"][0]["corners"]
        self.assertGreater(pcg.lots_stats(g, bad)["overlaps"], 0)
        bad = copy.deepcopy(L)
        bad["lots"][2]["grid"] = [r + "##########" for r in bad["lots"][2]["grid"]]
        self.assertGreater(pcg.lots_stats(g, bad)["out_of_lot"], 0)

    def test_street_floors_high_and_clumped_near_the_centre_but_loosely(self):
        # The band is what real buildings show: distance settles a part of the height, never most of it, and tall ones clump.
        share, near, middle, rim = [], [], [], []
        for sd in range(1, 9):
            g = pcg.streets(sd, 1200)
            L = pcg.lot_floors(pcg.street_lots(g, sd), sd, 45)
            f = [o["floors"] for o in L["lots"]]
            self.assertEqual((max(f), min(f)), (45, 1), sd)
            st = pcg.floors_stats(L)
            middle.append(st["floors_p50_centre"])
            rim.append(st["floors_p50_edge"])
            share.append(st["distance_share"])
            near.append(st["neighbour_r"])
        self.assertTrue(0.15 < sorted(share)[4] < 0.35, share)
        self.assertTrue(0.45 < sorted(near)[4] < 0.70, near)
        self.assertGreaterEqual(sorted(middle)[4], 5, middle)  # one seed in some is a flat town with its towers elsewhere
        self.assertLessEqual(max(rim), 3)
        # the floors dealt out at random: nothing left of the shape, and the check says so
        for o, v in zip(L["lots"], pcg.Rng(3, "shuffle").shuffle(f)):
            o["floors"] = v
        st = pcg.floors_stats(L)
        self.assertLess(st["distance_share"], 0.08)
        self.assertLess(abs(st["neighbour_r"]), 0.2)

    def test_street_floors_are_seeded_and_leave_the_lots_alone(self):
        g = pcg.streets(3, 300)
        plain = pcg.street_lots(g, 3)
        L = pcg.lot_floors(pcg.street_lots(g, 3), 3, 20)
        self.assertEqual(L, pcg.lot_floors(pcg.street_lots(g, 3), 3, 20))
        self.assertNotEqual([o["floors"] for o in L["lots"]], [o["floors"] for o in pcg.lot_floors(pcg.street_lots(g, 3), 4, 20)["lots"]])
        golden = hashlib.sha256(json.dumps([o["floors"] for o in L["lots"]]).encode()).hexdigest()[:16]
        self.assertEqual(golden, "d23afb2970a3f5a2")
        for o in L["lots"]:
            del o["floors"]
        self.assertEqual(L, plain)
        self.assertEqual({o["floors"] for o in pcg.lot_floors(plain, 3, 1)["lots"]}, {1})
        # a middle without lots (a park, a lake) still leaves the tallest building at the number asked for
        away = {"tile": plain["tile"], "setback": plain["setback"], "lots": [o for o in plain["lots"] if math.hypot(*o["origin"]) > 150]}
        self.assertGreater(len(away["lots"]), 20)
        self.assertEqual(max(o["floors"] for o in pcg.lot_floors(away, 3, 60)["lots"]), 60)
        # another centre moves the tall ones there
        far = pcg.lot_floors(pcg.street_lots(g, 3), 3, 40, centre=(200.0, 0.0))
        self.assertGreater(pcg.floors_stats(far, (200.0, 0.0))["floors_p50_centre"], pcg.floors_stats(far, (-200.0, 0.0))["floors_p50_centre"])
        self.assertEqual(pcg.lot_floors({"lots": []}, 1, 5), {"lots": []})
        self.assertEqual(pcg.floors_stats({"lots": []}), {"floors_max": 0})
        for bad in (0, -3, 201):
            with self.assertRaises(ValueError):
                pcg.lot_floors(plain, 1, bad)

    def test_street_floors_on_the_command_line(self):
        run = lambda *x: subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "streets", "--segments", "200"] + list(x),
                                        capture_output=True, text=True)
        self.assertNotIn("floors", run("--seed", "3", "--lots").stdout)
        st = json.loads(run("--seed", "3", "--floors", "12").stdout)
        self.assertEqual((st["floors"]["floors_max"], st["lots"]["rule_breaks"]), (12, 0))
        rows = json.loads(run("--range", "3", "--floors", "12").stdout)
        self.assertEqual((rows["floors_max_mid"], rows["lot_rule_breaks"]), (12, 0))
        self.assertTrue({"distance_share_mid", "neighbour_r_mid", "floors_p50_edge_mid"} <= set(rows))
        r = run("--floors", "0")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--floors must be 1-200", r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            pics = []
            for extra in (["--lots"], ["--floors", "12"], ["--floors", "1"]):
                f = os.path.join(tmp, "a.png")
                self.assertEqual(run("--seed", "3", "--out", f, *extra).returncode, 0)
                with open(f, "rb") as fh:
                    pics.append(fh.read())
            self.assertEqual(len(set(pics)), 3)

    def test_streets_tensor_field_aligns_and_stays_planar(self):
        for kind in pcg.STREET_FIELDS:
            for sd in range(1, 6):
                g = pcg.streets(sd, 400, field=kind)
                st = pcg.streets_stats(g)
                self.assertEqual((st["crossings"], st["near_duplicate_nodes"], st["out_of_bounds"], st["components"]),
                                 (0, 0, 0, 1), (kind, sd))
                self.assertTrue(st["euler_ok"])
                self.assertLess(pcg.field_alignment(g), 2.0, (kind, sd))
                plain = pcg.streets(sd, 400)
                self.assertGreater(pcg.field_alignment(plain, g["field"]), 8.0, (kind, sd))
            self.assertEqual(pcg.streets(4, 300, field=kind), pcg.streets(4, 300, field=kind))
        self.assertNotIn("field", pcg.streets(7, 300))
        golden = hashlib.sha256(json.dumps(pcg.streets(7, 300, field="mix"), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "15a15c2efb7404c7")
        with self.assertRaises(ValueError):
            pcg.street_field(1, "spiral")

    def test_streets_planar_connected_and_golden(self):
        for sd in range(1, 13):
            for br in (10, 35, 70):
                g = pcg.streets(sd, 500, branch=br)
                st = pcg.streets_stats(g)
                self.assertEqual((st["crossings"], st["near_duplicate_nodes"], st["out_of_bounds"], st["components"]),
                                 (0, 0, 0, 1), (sd, br))
                self.assertTrue(st["euler_ok"], (sd, br))
                self.assertGreaterEqual(st["edge_len_min"], 1.0)
        st = pcg.streets_stats(pcg.streets(1, 400))
        self.assertGreater(st["blocks"], 50)
        # a square with a tail: one block, area 100
        sq = {"size": 100.0, "nodes": [[0, 0], [10, 0], [10, 10], [0, 10], [20, 0]],
              "edges": [[0, 1, False], [1, 2, False], [2, 3, False], [0, 3, False], [1, 4, False]]}
        blocks, outer = pcg.street_faces(sq)
        self.assertEqual([b[0] for b in blocks], [100.0])
        self.assertEqual(len(outer), 1)
        self.assertEqual(pcg.streets(3, 200), pcg.streets(3, 200))
        golden = hashlib.sha256(json.dumps(pcg.streets(7, 300), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "28be843e0e07d4e3")
        for extra in (["--segments", "3"], ["--branch", "101"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "streets"] + extra,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, extra)
            self.assertIn("streets:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_rhythm_bad_args_are_clean_errors(self):
        for extra in (["--scale", "nope"], ["--voices", "kick:9"], ["--low", "60", "--high", "61"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "rhythm", "--steps", "8"] + extra,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, extra)
            self.assertIn("rhythm:", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_affix_bad_spec_is_clean_error(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
            json.dump({"rarities": {}, "affixes": []}, t)
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "affix", t.name],
                           capture_output=True, text=True)
        os.unlink(t.name)
        self.assertEqual(r.returncode, 2)
        self.assertIn("affix:", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_loot_prd_bad_table_is_clean_error(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
            json.dump({"a": 1, "b": 1, "c": 1}, t)
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "loot", t.name, "--mode", "prd"],
                           capture_output=True, text=True)
        os.unlink(t.name)
        self.assertEqual(r.returncode, 2)
        self.assertIn("prd needs exactly two entries", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_missing_grid_file_is_clean_error(self):
        for cmd in (["dmap"], ["path"], ["keylock"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py")] + cmd + ["no-such-grid.txt"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, cmd)
            self.assertIn("cannot read grid file", r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_missing_or_bad_input_file_is_clean_error(self):
        bad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_pcg.py")
        for cmd in (["wfc"], ["grammar"], ["loot"], ["markov"]):
            for path, msg in (("no-such-file.json", "cannot read"), (bad, "not valid JSON")):
                if cmd == ["markov"] and path == bad:
                    continue
                r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py")] + cmd + [path],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 2, (cmd, path, r.stderr))
                self.assertIn(msg, r.stderr)
                self.assertNotIn("Traceback", r.stderr)

    def test_dijkstra_map(self):
        g = ["#######", "#.....#", "#.###.#", "#.....#", "###.###", "#.....#", "#######"]
        d = pcg.dijkstra_map(g, [(1, 1)])
        self.assertEqual(d[(1, 1)], 0)
        self.assertEqual(d[(5, 3)], 6)
        self.assertEqual(max(d.values()), d[(5, 5)])
        floors = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch != "#"]
        self.assertEqual(len(d), len(floors))
        two = pcg.dijkstra_map(g, [(1, 1), (5, 5)])
        self.assertTrue(all(two[c] <= d[c] for c in d))
        flee = pcg.dijkstra_map(g, [(1, 1)], flee=1.2)
        self.assertLess(flee[(5, 5)], flee[(1, 1)])  # downhill leads away from the source
        cave = pcg.cave(4, 40, 20)
        a = pcg.dijkstra_map(cave, [(x, y) for y, r in enumerate(cave) for x, ch in enumerate(r) if ch != "#"][:1])
        self.assertEqual(a, pcg.dijkstra_map(cave, [min(a, key=lambda c: (c[1], c[0]))]))

    def test_dla_one_region(self):
        for s in range(1, 6):
            g = pcg.dla(s, 40, 20)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertGreaterEqual(m["floor_share"], 0.2, s)
        self.assertEqual(h(pcg.dla(3, 40, 20)), h(pcg.dla(3, 40, 20)))
        self.assertNotEqual(h(pcg.dla(3, 40, 20)), h(pcg.dla(4, 40, 20)))

    def test_floorplan_rooms_doors(self):
        for s in range(1, 13):
            g, rooms, doors = pcg._floorplan(s, 61, 33)
            rows = ["".join(r) for r in g]
            self.assertEqual(pcg.grid_metrics(rows)["regions"], 1, s)
            for x0, y0, x1, y1 in rooms:
                self.assertTrue(3 <= x1 - x0 + 1 <= 9 and 3 <= y1 - y0 + 1 <= 9, (s, x0, y0, x1, y1))
            touched = {d[0] for d in doors} | {d[1] for d in doors}
            self.assertEqual(touched - {-1}, set(range(len(rooms))), s)
            self.assertEqual(sum(1 for d in doors if d[1] == -1), 1, s)
            self.assertGreaterEqual(len(doors), len(rooms), s)
        self.assertEqual(h(pcg.floorplan(3, 50, 25)), h(pcg.floorplan(3, 50, 25)))
        self.assertNotEqual(h(pcg.floorplan(3, 50, 25)), h(pcg.floorplan(4, 50, 25)))
        self.assertEqual(pcg.floorplan(1, 4, 4), ["####"] * 4)

    def test_rogue_connected_grid(self):
        for s in range(1, 8):
            g = pcg.rogue(s, 60, 24)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertGreaterEqual(m["floor_share"], 0.1, s)
        self.assertEqual(h(pcg.rogue(3, 60, 24)), h(pcg.rogue(3, 60, 24)))
        self.assertNotEqual(h(pcg.rogue(3, 60, 24)), h(pcg.rogue(4, 60, 24)))
        self.assertEqual(pcg.rogue(1, 8, 8), ["#" * 8] * 8)

    def test_sieve_rooms_one_region(self):
        for s in range(1, 8):
            g = pcg.sieve(s, 61, 33)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertGreaterEqual(sum(r.count(pcg.FLOOR) for r in g) / (61 * 33), 0.1, s)
        self.assertEqual(h(pcg.sieve(3, 61, 33)), h(pcg.sieve(3, 61, 33)))
        self.assertNotEqual(h(pcg.sieve(3, 61, 33)), h(pcg.sieve(4, 61, 33)))
        self.assertEqual(pcg.sieve(1, 8, 8), ["#" * 8] * 8)

    def test_ruin_weathered_one_region(self):
        for s in range(1, 8):
            base, g = pcg.sieve(s, 61, 33), pcg.ruin(s, 61, 33)
            self.assertEqual(pcg.grid_metrics(g)["regions"], 1, s)
            fb, fg = sum(r.count(pcg.FLOOR) for r in base), sum(r.count(pcg.FLOOR) for r in g)
            self.assertGreater(fg, fb, s)
            self.assertTrue(all(cg == pcg.FLOOR for rb, rg in zip(base, g) for cb, cg in zip(rb, rg) if cb == pcg.FLOOR), s)
            self.assertEqual(g[0], "#" * 61)
            self.assertEqual(g[-1], "#" * 61)
        self.assertEqual(h(pcg.ruin(3, 61, 33)), h(pcg.ruin(3, 61, 33)))
        self.assertNotEqual(h(pcg.ruin(3, 61, 33)), h(pcg.ruin(4, 61, 33)))
        self.assertEqual(pcg.weather(["#" * 5] * 5, 1), ["#" * 5] * 5)
        self.assertEqual(pcg.weather(pcg.sieve(2, 61, 33), 9, passes=0), pcg.sieve(2, 61, 33))

    def test_lockkey_gated_and_solvable(self):
        locked_somewhere = 0
        for s in range(1, 21):
            g = pcg.lockkey(s, 61, 33)
            self.assertEqual(pcg.grid_metrics(g)["regions"], 1, s)
            r = pcg.keylock(g)
            self.assertTrue(r["solvable"], s)
            doors = sorted({ch for row in g for ch in row if "A" <= ch <= "Z" and ch not in "SE"})
            keys = sorted({ch for row in g for ch in row if "a" <= ch <= "z"})
            self.assertEqual([d.lower() for d in doors], keys, s)
            self.assertEqual(r["keys_used"], keys, s)
            for k in keys:  # every door is a real gate: drop its key, the map is unsolvable
                no_key = [row.replace(k, pcg.FLOOR) for row in g]
                self.assertFalse(pcg.keylock(no_key)["solvable"], (s, k))
            locked_somewhere += bool(keys)
        self.assertGreaterEqual(locked_somewhere, 18)
        m = pcg.grid_metrics(pcg.lockkey(3, 61, 33))
        self.assertEqual(m["locks"], 3)
        self.assertGreater(m["solve_steps"], m["span_path"] // 2)
        self.assertEqual(h(pcg.lockkey(3, 61, 33)), h(pcg.lockkey(3, 61, 33)))
        self.assertNotEqual(h(pcg.lockkey(3, 61, 33)), h(pcg.lockkey(4, 61, 33)))
        self.assertEqual(pcg.lockkey(1, 8, 8), ["#" * 8] * 8)
        self.assertEqual([r.translate(str.maketrans("SEabcABC", "........")) for r in pcg.lockkey(5, 61, 33)],
                         pcg.sieve(5, 61, 33))

    def test_cyclic_loop_valve_and_lock(self):
        steps = set()
        for s in range(1, 21):
            g = pcg.cyclic(s, 61, 33)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertEqual((m["locks"], m["valves"]), (1, 1), s)
            r = pcg.keylock(g)
            self.assertTrue(r["solvable"], s)
            self.assertEqual(r["keys_used"], ["a"], s)
            self.assertFalse(pcg.keylock([row.replace("a", pcg.FLOOR) for row in g])["solvable"], s)
            walled = [row.replace(">", pcg.WALL).replace("<", pcg.WALL) for row in g]
            self.assertEqual(pcg.grid_metrics(walled)["regions"], 1, s)  # the valve closes a loop
            steps.add(m["solve_steps"])
        self.assertGreaterEqual(len(steps), 12)  # expressive range: solve length varies
        self.assertEqual(h(pcg.cyclic(3, 61, 33)), h(pcg.cyclic(3, 61, 33)))
        self.assertNotEqual(h(pcg.cyclic(3, 61, 33)), h(pcg.cyclic(4, 61, 33)))
        self.assertEqual(pcg.cyclic(1, 8, 8), ["#" * 8] * 8)
        self.assertEqual([r.translate(str.maketrans("SEaA<>", "......")) for r in pcg.cyclic(5, 61, 33)]
                         [0], pcg.sieve(5, 61, 33)[0])

    def test_mission_graph_rendered_onto_rooms(self):
        mg = pcg.mission_graph(7, 5, 2, 2)
        self.assertEqual(mg["rules"], ["lock", "lock", "loop", "loop"])
        self.assertEqual(sorted(d for _, _, d in mg["edges"] if d), ["A", "B"])
        self.assertEqual(len(mg["edges"]), len(mg["nodes"]) - 1 + 2)  # two loops
        steps = set()
        for s in range(1, 21):
            g = pcg.mission(s, 61, 33)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertEqual(m["locks"], 2, s)
            r = pcg.keylock(g)
            self.assertTrue(r["solvable"], s)
            self.assertEqual(r["keys_used"], ["a", "b"], s)
            for k in "ab":  # every lock is a true gate
                self.assertFalse(pcg.keylock([row.replace(k, pcg.FLOOR) for row in g])["solvable"], (s, k))
            steps.add(m["solve_steps"])
        self.assertGreaterEqual(len(steps), 10)
        self.assertEqual(h(pcg.mission(3, 61, 33)), h(pcg.mission(3, 61, 33)))
        self.assertNotEqual(h(pcg.mission(3, 61, 33)), h(pcg.mission(4, 61, 33)))
        self.assertEqual(pcg.mission(1, 8, 8), ["#" * 8] * 8)
        small = pcg.mission(2, 22, 15)  # graph shrinks to fit: still solvable
        self.assertTrue(pcg.keylock(small)["solvable"])

    def test_mission_valves_and_secrets(self):
        self.assertEqual(pcg.mission(3, 61, 33, valves=0, secrets=0), pcg.mission(3, 61, 33))
        mg = pcg.mission_graph(7, 5, 2, 2, valves=1)
        self.assertEqual(mg["rules"], ["lock", "lock", "loop", "loop", "valve"])
        self.assertEqual(pcg.mission_graph(7, 5, 2, 2)["edges"], mg["edges"])  # own stream
        nv = ns = shorter = 0
        for s in range(1, 21):
            g, gr = pcg.mission_plan(s, 61, 33, valves=2, secrets=2)
            self.assertEqual((g, gr), pcg.mission_plan(s, 61, 33, valves=2, secrets=2))
            r = pcg.keylock(g)
            self.assertTrue(r["solvable"], s)
            self.assertTrue(pcg.keylock(g, secrets=False)["solvable"], s)  # secrets optional
            self.assertLessEqual(r["steps"], pcg.keylock(g, secrets=False)["steps"], s)
            shorter += r["steps"] < pcg.keylock(g, secrets=False)["steps"]
            for k in "ab":  # secrets never bypass a lock
                self.assertFalse(pcg.keylock([row.replace(k, pcg.FLOOR) for row in g])["solvable"], (s, k))
            for a, b, kind in gr["edges"]:
                (ax, ay), (bx, by) = gr["pos"][str(a)], gr["pos"][str(b)]
                if kind == ">":
                    nv += 1
                    self.assertEqual(ay, by)
                    self.assertIn("<" if ax > bx else ">", "".join(g))
                ns += kind == "%"
            self.assertEqual(sum(r.count("%") for r in g), sum(k == "%" for _, _, k in gr["edges"]))
            self.assertEqual(gr["rules"].count("valve"), sum(k == ">" for _, _, k in gr["edges"]))
        self.assertGreaterEqual(nv, 20)
        self.assertGreaterEqual(ns, 10)  # needs 4-adjacent rooms 3+ steps apart
        self.assertGreaterEqual(shorter, 5)
        out = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "mission", "--seed", "4",
                              "--width", "61", "--height", "33", "--valves", "1", "--secrets", "1", "--json"],
                             capture_output=True, text=True, check=True).stdout
        d = json.loads(out)
        self.assertTrue(d["keylock"]["solvable"])
        self.assertIn("valve", d["graph"]["rules"])

    def test_texsynth_quilt_and_efros(self):
        import tempfile
        PCG = os.path.join(SK, "scripts", "pcg.py")
        ex = [list(r) for r in pcg.TEXSYNTH_EXEMPLARS["bricks"]]
        dig = lambda r: hashlib.sha256(json.dumps(r["out"]).encode()).hexdigest()[:16]
        q = pcg.texsynth(ex, 48, 24, 1)
        self.assertEqual(q, pcg.texsynth(ex, 48, 24, 1))
        self.assertEqual(dig(q), "896160b5097b9114")
        self.assertEqual(dig(pcg.texsynth(ex, 48, 24, 1, "efros")), "a52caa07b6c6657d")
        st = pcg.texsynth_stats(ex, q["out"], q["src"])
        self.assertEqual(st["rule_breaks"], [])
        self.assertGreater(st["window_match"], 0.95)
        self.assertLess(st["baseline_match"], 0.1)
        # a cell that differs from its claimed source is caught
        bad = [r[:] for r in q["out"]]
        bad[0][0] = "." if bad[0][0] == "#" else "#"
        self.assertTrue(pcg.texsynth_stats(ex, bad, q["src"])["rule_breaks"])
        r = pcg.texsynth_range(ex, 10)
        self.assertEqual((r["rule_breaks"], r["distinct"]), (0, 10))
        # RGB exemplar from a P3 PPM, PNG out
        d = tempfile.mkdtemp()
        ppm = os.path.join(d, "ex.ppm")
        px = [(255 * ((x // 2 + y // 2) % 2), 40 * x % 256, 30 * y % 256) for y in range(8) for x in range(8)]
        with open(ppm, "w") as f:
            f.write("P3\n# test\n8 8\n255\n" + " ".join(str(v) for p in px for v in p) + "\n")
        ex2, rgb = pcg.texsynth_read(ppm)
        self.assertTrue(rgb)
        r2 = pcg.texsynth(ex2, 20, 12, 3, rgb=True)
        self.assertEqual(pcg.texsynth_stats(ex2, r2["out"], r2["src"], rgb=True)["rule_breaks"], [])
        out = subprocess.run([sys.executable, PCG, "texsynth", "--exemplar", ppm, "--out", os.path.join(d, "o.png")],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        bad = subprocess.run([sys.executable, PCG, "texsynth", "--exemplar", os.path.join(d, "none.ppm")],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)

    def test_verse_meter_rhyme_and_checker(self):
        x = pcg.verse(1, "sonnet")
        self.assertEqual(x, pcg.verse(1, "sonnet"))
        digest = hashlib.sha256(json.dumps(x).encode()).hexdigest()[:16]
        self.assertEqual(digest, "4de3a08d6b256526")
        self.assertEqual(len(x["lines"]), 14)
        self.assertEqual(pcg.verse_stats(x)["rule_breaks"], [])
        # a broken rhyme, an off-meter line and an unknown word are all caught from the text alone
        bad = json.loads(json.dumps(x))
        bad["lines"][2]["text"] = bad["lines"][0]["text"]
        self.assertTrue(pcg.verse_stats(bad)["rule_breaks"])
        bad = json.loads(json.dumps(x))
        bad["lines"][0]["text"] = "The silver river holds the stone."
        self.assertTrue(any("meter" in b for b in pcg.verse_stats(bad)["rule_breaks"]))
        bad["lines"][0]["text"] = "Zorp."
        self.assertTrue(any("unknown" in b for b in pcg.verse_stats(bad)["rule_breaks"]))
        h = pcg.verse(3, "haiku")
        self.assertEqual([len(l["stress"]) for l in h["lines"]], [5, 7, 5])
        for form in ("couplet", "limerick", "haiku", "trochaic"):
            r = pcg.verse_range(15, form)
            self.assertEqual((r["fails"], r["rule_breaks"], r["distinct"]), (0, 0, 15), form)
        c = pcg.verse(2, scheme="AAB", meter="01010101")
        self.assertEqual(pcg.verse_stats(c)["rule_breaks"], [])
        with self.assertRaises(ValueError):
            pcg.verse_lexicon(["moon x oon"])
        out = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "verse", "--form", "limerick", "--seed", "4", "--stats"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        bad = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "verse", "--meter", "01a"], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)

    def test_conlang_phonotactics_and_distinct(self):
        x = pcg.conlang(1)
        self.assertEqual(x, pcg.conlang(1))
        digest = hashlib.sha256(json.dumps(x, ensure_ascii=False).encode()).hexdigest()[:16]
        self.assertEqual(digest, "10ad81ea7cdb67ee")
        self.assertEqual(pcg.conlang_stats(x)["rule_breaks"], [])
        self.assertEqual(len(x["places"]), 8)
        self.assertEqual(len(x["people"]), 8)
        lang = x["lang"]
        # a phoneme outside the inventory, a banned pair and a geminate are all rejected
        self.assertFalse(pcg.conlang_valid(lang, ["a", "q", "a"]))
        a, b = next(p for p in lang["bans"] if p[0] != "V")
        self.assertFalse(pcg.conlang_valid(lang, ["a", a, b, "a"]))
        self.assertFalse(pcg.conlang_valid(lang, ["k", "a", "t", "t", "a"]))
        bad = dict(x, lexicon=x["lexicon"] + [{"ph": ["a", "q"], "text": "aq", "gloss": "x"}])
        self.assertTrue(pcg.conlang_stats(bad)["rule_breaks"])
        r = pcg.conlang_range(20)
        self.assertEqual(r["rule_breaks"], 0)
        self.assertEqual(r["distinct"], 20)
        self.assertLess(r["cross_pass_p50"], 0.2)

    def test_history_chronicle_replays(self):
        x = pcg.history(1)
        self.assertEqual(x, pcg.history(1))
        digest = hashlib.sha256(json.dumps(x["chronicle"]).encode()).hexdigest()[:16]
        self.assertEqual((digest, len(x["chronicle"])), ("5617ae258c68b5d3", 104))
        self.assertEqual(pcg.history_stats(x)["rule_breaks"], [])
        self.assertEqual(pcg.history_stats(json.loads(json.dumps(x)))["rule_breaks"], [])
        # a faction acting after its fall, or a made-up faction, is caught
        ch = x["chronicle"]
        fell = next(e for e in ch if e["kind"] == "fall")
        bad = dict(x, chronicle=ch + [{"year": x["years"], "kind": "war", "actors": [fell["actors"][0], fell["actors"][1]]}])
        self.assertTrue(pcg.history_stats(bad)["rule_breaks"])
        bad = dict(x, chronicle=ch + [{"year": x["years"], "kind": "peace", "actors": [0, 99]}])
        self.assertTrue(pcg.history_stats(bad)["rule_breaks"])
        self.assertEqual(len(pcg.history_text(x)), len(ch))
        r = pcg.history_range(10)
        self.assertEqual(r["rule_breaks"], 0)
        self.assertEqual(r["distinct"], 10)

    def test_saga_names_and_hooks(self):
        x = pcg.saga(1)
        self.assertEqual(x, pcg.saga(1))
        st = pcg.saga_stats(x)
        self.assertEqual(st["rule_breaks"], [])
        self.assertGreaterEqual(st["hooks"], 1)
        # history underneath is unchanged by naming
        self.assertEqual(x["history"]["chronicle"], pcg.history(1)["chronicle"])
        # default quest pools are untouched when no pools are given
        self.assertEqual(pcg.quest(3), pcg.quest(3, pools=None))
        # a target not from the history, or a name outside the language, is caught
        bad = json.loads(json.dumps(x))
        bad["hooks"][0]["quest"]["tree"].append({"action": "goto", "target": "the old mill"})
        self.assertTrue(pcg.saga_stats(bad)["rule_breaks"])
        bad = json.loads(json.dumps(x))
        bad["names"]["regions"][0]["ph"] = ["zz", "zz", "zz"]
        self.assertTrue(pcg.saga_stats(bad)["rule_breaks"])
        r = pcg.saga_range(10)
        self.assertEqual(r["rule_breaks"], 0)
        self.assertEqual(r["distinct"], 10)

    def test_saga_giver_dialogue(self):
        self.assertEqual(pcg.cl_cap("'adu"), "'Adu")
        self.assertEqual(pcg.cl_cap("ba"), "Ba")
        self.assertEqual(pcg.cl_cap("'"), "'")
        for s in range(1, 8):
            sg = pcg.saga(s)
            for k in ("regions", "factions", "rulers"):
                for n in sg["names"][k]:
                    first = next(c for c in n["text"] if c.isalpha())
                    self.assertTrue(first.isupper(), n["text"])
            dls = pcg.saga_dialogues(sg)
            self.assertEqual(pcg.saga_dialogue_stats(sg, dls), [])
            self.assertEqual(sorted(n for d in dls for n in d["hooks"]), list(range(len(sg["hooks"]))))
        sg = pcg.saga(1)
        dls = pcg.saga_dialogues(sg)
        self.assertEqual(dls, pcg.saga_dialogues(pcg.saga(1)))
        bad = json.loads(json.dumps(dls))
        bad[0]["giver"] = (bad[0]["giver"] + 1) % len(sg["history"]["factions"])
        self.assertTrue(pcg.saga_dialogue_stats(sg, bad))
        bad = json.loads(json.dumps(dls))
        n = bad[0]["hooks"][0]
        bad[0]["nodes"]["h%d_2" % n]["choices"][0] = {"text": "No.", "end": "farewell"}
        self.assertTrue(pcg.saga_dialogue_stats(sg, bad))
        for extra in (["--dialogue", "--json"], ["--dialogue"], ["--stats"]):
            r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "saga", "--seed", "1"] + extra,
                               capture_output=True)
            self.assertEqual(r.returncode, 0, extra)

    def test_dialogue_graph_checks(self):
        d = pcg.dialogue(1)
        self.assertEqual(d, pcg.dialogue(1))
        self.assertEqual(hashlib.sha256(json.dumps(d).encode()).hexdigest()[:16], "925c856c2f435045")
        st = pcg.dialogue_stats(d)
        self.assertEqual(st["rule_breaks"], [])
        self.assertIn("farewell", st["endings"])
        # an unreachable node, a test on a flag nothing sets, a loop, a stuck node and a dead flag are all caught
        bad = json.loads(json.dumps(d))
        bad["nodes"]["orphan"] = {"speaker": "x", "text": "?", "choices": [{"text": "bye", "end": "farewell"}]}
        self.assertTrue(any("unreachable" in b for b in pcg.dialogue_stats(bad)["rule_breaks"]))
        bad = json.loads(json.dumps(d))
        bad["nodes"]["hub"]["choices"][0]["if"] = ["has_key"]
        self.assertTrue(any("nothing sets" in b for b in pcg.dialogue_stats(bad)["rule_breaks"]))
        loop = {"start": "a", "nodes": {"a": {"choices": [{"text": "x", "goto": "b"}, {"text": "q", "end": "done"}]},
                                       "b": {"choices": [{"text": "y", "goto": "a"}]}}}
        self.assertTrue(any("loop" in b for b in pcg.dialogue_stats(loop)["rule_breaks"]))
        stuck = {"start": "a", "nodes": {"a": {"choices": [{"text": "x", "goto": "b", "set": ["k"]}]},
                                        "b": {"choices": [{"text": "y", "end": "done", "if": ["!k"]}]}}}
        br = pcg.dialogue_stats(stuck)["rule_breaks"]
        self.assertTrue(any("stuck" in b for b in br) and any("never enabled" in b for b in br))
        dead = {"start": "a", "nodes": {"a": {"choices": [{"text": "x", "end": "done"}]},
                                       "b": {"choices": [{"text": "y", "end": "done", "set": ["k"]}]}}}
        self.assertTrue(any("flag k never set" in b for b in pcg.dialogue_stats(dead)["rule_breaks"]))
        # a graph by hand may loop, as long as every state still reaches an ending
        st = pcg.dialogue_stats(loop, loops_ok=True)
        self.assertEqual((st["rule_breaks"], st["loops"], st["paths"], st["endings"]), ([], ["a"], None, ["done"]))
        trap = {"start": "a", "nodes": {"a": {"choices": [{"goto": "a"}, {"goto": "b"}, {"goto": "k", "set": ["key"]}, {"end": "out"}]},
                                       "k": {"choices": [{"goto": "b"}]},
                                       "b": {"choices": [{"goto": "b"}, {"end": "free", "if": ["key"]}]}}}
        st = pcg.dialogue_stats(trap, loops_ok=True)  # b is a trap only for who comes without the key
        self.assertEqual(st["rule_breaks"], ["a choice 1 leads to b with flags -: no ending can be reached from there"])
        self.assertEqual(st["loops"], ["a", "b"])
        trap["nodes"]["a"]["choices"][3] = {"goto": "a"}
        del trap["nodes"]["b"]["choices"][1]
        self.assertIn("no ending can be reached from the start", pcg.dialogue_stats(trap, loops_ok=True)["rule_breaks"])
        for g, code in ((loop, 0), (trap, 1)):
            with tempfile.TemporaryDirectory() as tmp:
                f = os.path.join(tmp, "g.json")
                with open(f, "w", encoding="utf-8") as h:
                    json.dump(g, h)
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(pcg.main(["dialogue", "--check", f]), code)
        for t in (1, 4, 7):
            r = pcg.dialogue_range(20, topics=t)
            self.assertEqual(r["rule_breaks"], 0)
            self.assertGreaterEqual(r["distinct"], 19)
        self.assertEqual(pcg.dialogue(5, role="guard")["role"], "guard")

    def test_forest_succession_and_checks(self):
        x = pcg.forest(1, w=24, h=24, years=200)
        self.assertEqual(x, pcg.forest(1, w=24, h=24, years=200))
        st = pcg.forest_stats(x)
        self.assertEqual(st["rule_breaks"], [])
        self.assertTrue(st["succession"])
        self.assertEqual(st["pioneer"], "birch")
        # a census that does not match births and deaths, a wrong light value, or an over-tall tree is caught
        bad = json.loads(json.dumps(x))
        bad["series"][40]["oak"] += 1
        self.assertTrue(pcg.forest_stats(bad)["rule_breaks"])
        bad = json.loads(json.dumps(x))
        bad["final"][0]["light"] += 1
        self.assertTrue(pcg.forest_stats(bad)["rule_breaks"])
        bad = json.loads(json.dumps(x))
        bad["final"][0]["h"] = 999
        self.assertTrue(pcg.forest_stats(bad)["rule_breaks"])
        m = pcg.forest_map(x)
        self.assertEqual((len(m), len(m[0])), (24, 24))
        r = pcg.forest_range(4, w=20, h=20, years=150)
        self.assertEqual(r["rule_breaks"], 0)
        self.assertEqual(r["distinct"], 4)

    def test_ecosim_ledger_and_range(self):
        x = pcg.ecosim(1)
        self.assertEqual(x, pcg.ecosim(1))
        digest = hashlib.sha256(json.dumps(x["series"]).encode()).hexdigest()[:16]
        self.assertEqual((digest, len(x["series"])), ("7dbf58c45a56b311", 801))
        st = pcg.ecosim_stats(x)
        self.assertEqual(st["rule_breaks"], [])
        self.assertTrue(st["coexist"] and st["oscillating"])
        # a population that does not match its births and deaths, or a negative count, is caught
        bad = json.loads(json.dumps(x))
        bad["series"][50]["prey"] += 1
        self.assertTrue(pcg.ecosim_stats(bad)["rule_breaks"])
        bad = json.loads(json.dumps(x))
        bad["series"][-1]["pred"] = -1
        self.assertTrue(pcg.ecosim_stats(bad)["rule_breaks"])
        # no predators: prey alone, outcome says so
        self.assertEqual(pcg.ecosim_stats(pcg.ecosim(2, predators=0, steps=100))["outcome"], "predators extinct")
        # a clean sine is periodic, flat noise is not
        import math
        self.assertEqual(pcg.eco_period([round(100 + 50 * math.sin(2 * math.pi * t / 40)) for t in range(400)])[0], 40)
        self.assertIsNone(pcg.eco_period([5] * 200)[0])
        r = pcg.ecosim_range(6)
        self.assertEqual(r["rule_breaks"], 0)
        self.assertEqual(r["distinct"], 6)
        self.assertGreaterEqual(r["coexist_rate"], 0.8)

    def test_sokoban_solver_and_generator(self):
        # one box one push from its goal; a box in a dead corner is unsolvable
        w, g, b, pl = pcg.soko_parse(["#####", "#@$.#", "#####"])
        sol, _, _ = pcg.soko_solve(w, g, b, pl)
        self.assertEqual(sol, [(2, 1, "R")])
        w, g, b, pl = pcg.soko_parse(["#####", "#$ @#", "#  .#", "#####"])
        self.assertIsNone(pcg.soko_solve(w, g, b, pl)[0])
        with self.assertRaises(ValueError):
            pcg.soko_parse(["####", "#$.#", "####"])
        lvl = pcg.sokoban(1)
        self.assertEqual((h(lvl["rows"]), lvl["pushes"]), ("015cdd43ac584aa5", 14))
        self.assertEqual(lvl, pcg.sokoban(1))
        self.assertEqual(pcg.sokoban_stats(lvl)["rule_breaks"], [])
        bad = dict(lvl, solution=lvl["solution"][:-1])
        self.assertTrue(pcg.sokoban_stats(bad)["rule_breaks"])
        r = pcg.sokoban_range(4)
        self.assertEqual((r["rule_breaks"], r["no_level"]), (0, 0))

    def test_life_rules_and_periods(self):
        self.assertEqual(pcg.life_rule("B3/S23"), pcg.life_rule("23/3"))
        self.assertEqual(pcg.life_rule("S23/B3"), pcg.life_rule("life"))
        self.assertEqual(pcg.life_rule("/2/3"), pcg.life_rule("brian"))
        self.assertEqual(pcg.rule_text(pcg.life_rule("brian")), "B2/S/C3")
        for bad in ("B9/S2", "X3", "B3/S23/C1", "1/2/3/4"):
            with self.assertRaises(ValueError):
                pcg.life_rule(bad)
        blinker = pcg.life_parse([".....", "..#..", "..#..", "..#..", "....."])
        self.assertEqual(pcg.life(0, 0, 0, "life", grid=blinker)[1]["period"], 2)
        block = pcg.life_parse(["....", ".##.", ".##.", "...."])
        self.assertEqual(pcg.life(0, 0, 0, "life", grid=block)[1]["period"], 1)
        self.assertEqual(pcg.life(0, 0, 0, "life", grid=pcg.life_parse(["...", ".#.", "..."]))[1]["period"], 0)
        glider = pcg.life_parse([".#......", "..#.....", "###.....", "........", "........", "........", "........", "........"])
        st = pcg.life(0, 0, 0, "life", steps=100, wrap=True, grid=glider)[1]
        self.assertEqual((st["period"], st["population"]), (32, 5))  # 8x8 torus: back home after 32 steps
        r = pcg.life_rule("brian")
        g = pcg.life_soup(5, 30, 20)
        for _ in range(6):
            n = pcg.life_step(g, r, True)
            self.assertEqual(pcg.life_check(g, n, r, True), 0)
            self.assertTrue(all(v != 1 or g[y][x] == 0 for y, row in enumerate(n) for x, v in enumerate(row)))  # brian: no survival
            g = n
        res = pcg.life_range(12, 32, 20, "highlife", wrap=True, steps=60)
        self.assertEqual(res["rule_breaks"], 0)
        self.assertGreater(res["distinct_finals"], 8)
        self.assertEqual(h(pcg.life_text(pcg.life(7, 40, 20)[0])), h(pcg.life_text(pcg.life(7, 40, 20)[0])))
        self.assertEqual(h(pcg.life_text(pcg.life(7, 40, 20, "B2/S/C3", steps=20)[0])), "30c53c8d7a9044c6")

    def test_life_ltl_hex_and_rle(self):
        # range-1 LtL is plain Life: the summed-area stepper must match the 3x3 stepper
        ltl = pcg.life_rule("R1,C0,M0,S2..3,B3,NM")
        self.assertEqual(ltl[:3], pcg.life_rule("life"))
        for wrap in (False, True):
            g = pcg.life_soup(3, 23, 17)
            for _ in range(5):
                n = pcg.life_step(g, pcg.life_rule("life"), wrap)
                self.assertEqual(pcg.life_step(g, ltl, wrap), n)
                g = n
        self.assertEqual(pcg.rule_text(pcg.life_rule("bosco")), "R5,C0,M1,S34..58,B34..45,NM")
        self.assertEqual(pcg.rule_text(pcg.life_rule("B2/S34H")), "B2/S34H")
        self.assertEqual(len(pcg.life_offsets("hex", 1)), 6)
        self.assertEqual(len(pcg.life_offsets("vonneumann", 2)), 12)
        self.assertEqual(len(pcg.life_offsets("hex", 2)), 18)
        for bad in ("B7/S2H", "B5/SV", "R0,C0,S1,B1", "R1,C0,M0,S2..12,B3,NM", "R2,C0,M0,S2,B3,NQ"):
            with self.assertRaises(ValueError):
                pcg.life_rule(bad)
        for rule in ("bosco", "B2/S34H", "R2,C3,M0,S2..5,B3..4,NN", "B2/S/C4V"):
            r = pcg.life_rule(rule)
            g = pcg.life_soup(9, 30, 22, 40)
            for _ in range(4):
                n = pcg.life_step(g, r, True)
                self.assertEqual(pcg.life_check(g, n, r, True), 0, rule)
                self.assertEqual(pcg.life_check(g, n, r, False) > 0 or n == pcg.life_step(g, r, False), True)
                self.assertEqual(pcg.life_check(g, pcg.life_step(g, r, False), r, False), 0, rule)
                g = n
            # RLE round trip, Generations states included
            back, rr = pcg.life_rle_parse(pcg.life_rle(g, r))
            self.assertEqual((back, pcg.life_rule(rr)), (g, r))
        glider = pcg.life_rle_parse(["#C glider", "x = 3, y = 3, rule = B3/S23", "bob$2bo$3o!"])
        self.assertEqual(glider, (pcg.life_parse([".#.", "..#", "###"]), "B3/S23"))
        self.assertEqual(pcg.life_rle_parse(["x = 2, y = 4", "o3$bo!"])[0], [[1, 0], [0, 0], [0, 0], [0, 1]])
        with self.assertRaises(ValueError):
            pcg.life_rle_parse(["bo$!"])
        self.assertEqual(h(pcg.life_text(pcg.life(7, 40, 30, "majority", fill=50, steps=10, wrap=True)[0])),
                         h(pcg.life_text(pcg.life(7, 40, 30, "majority", fill=50, steps=10, wrap=True)[0])))

    def test_version_matches_plugin(self):
        with open(os.path.join(SK, "..", "..", "plugin.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], pcg.VERSION)
        for rel in (("..", "..", ".claude-plugin", "plugin.json"),):
            with open(os.path.join(SK, *rel), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["version"], pcg.VERSION)
        with open(os.path.join(SK, "SKILL.md"), encoding="utf-8") as f:
            self.assertIn('version: "%s"' % pcg.VERSION, f.read(), "SKILL.md metadata.version is stale")

    def test_keylock_valve_one_way(self):
        self.assertTrue(pcg.keylock(["#####", "#S>E#", "#####"])["solvable"])
        self.assertFalse(pcg.keylock(["#####", "#S<E#", "#####"])["solvable"])
        self.assertFalse(pcg.keylock(["#####", "#E>S#", "#####"])["solvable"])

    def test_prim_perfect_maze(self):
        for s in range(1, 8):
            g = pcg.prim(s, 41, 21)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            floor = sum(r.count(pcg.FLOOR) for r in g)
            self.assertEqual(floor, 2 * 20 * 10 - 1, s)  # spanning tree: cells + (cells - 1) links
        self.assertEqual(h(pcg.prim(3, 41, 21)), h(pcg.prim(3, 41, 21)))
        self.assertNotEqual(h(pcg.prim(3, 41, 21)), h(pcg.maze(3, 41, 21)))
        self.assertEqual(pcg.prim(1, 2, 2), ["##"] * 2)

    def test_spacecol_one_tree(self):
        for s in range(1, 6):
            g = pcg.spacecol(s, 40, 20)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertGreaterEqual(m["floor_share"], 0.1, s)
        self.assertEqual(h(pcg.spacecol(3, 40, 20)), h(pcg.spacecol(3, 40, 20)))
        self.assertNotEqual(h(pcg.spacecol(3, 40, 20)), h(pcg.spacecol(4, 40, 20)))

    def test_deterministic_and_varied(self):
        self.assertEqual(h(pcg.cave(5, 40, 20)), h(pcg.cave(5, 40, 20)))
        self.assertNotEqual(h(pcg.cave(5, 40, 20)), h(pcg.cave(6, 40, 20)))


class TestOthers(unittest.TestCase):
    def test_scatter_layers(self):
        r = pcg.scatter("1", 96, 96)
        self.assertTrue(r["ok"], r["layers"])
        lim = {l[0]: l for l in pcg.SCATTER_LAYERS}
        for q in r["points"]:
            self.assertLessEqual(q["slope"], lim[q["kind"]][2] + 1e-9)
            lo, hi = lim[q["kind"]][3]
            self.assertTrue(lo <= q["alt"] <= hi)
        cam = pcg.scatter("1", 96, 96, (48, 48, 0), 30, 90)
        self.assertLess(cam["count"], r["count"])
        for q in cam["points"]:
            self.assertLessEqual((q["x"] - 48) ** 2 + (q["y"] - 48) ** 2, 30 ** 2)
        self.assertEqual(r, pcg.scatter("1", 96, 96))

    def test_poisson_spacing(self):
        pts = pcg.poisson("p", 60, 60, 6)
        self.assertGreater(len(pts), 30)
        self.assertGreaterEqual(pcg.min_spacing(pts), 6 - 1e-3)

    def test_wfc_respects_adjacency(self):
        with open(os.path.join(SK, "examples", "pipes.json")) as f:
            ts = json.load(f)
        g, _ = pcg.wfc("w", ts, 16, 8)
        self.assertIsNotNone(g)
        for y in range(8):
            for x in range(15):
                self.assertIn(g[y][x + 1], ts["adj"][g[y][x]]["R"])

    def test_lsys(self):
        self.assertEqual(pcg.lsys("A", {"A": "AB", "B": "A"}, 4), "ABAABABA")

    def test_stochastic_lsys_needs_seed(self):
        with self.assertRaises(ValueError):
            pcg.lsys("F", {"F": [["F+", 1], ["F-", 1]]}, 2)

    def test_grammar_lint(self):
        self.assertEqual(pcg.grammar_lint({"origin": "#a# #b#", "a": "x", "z": "y"}, "origin"),
                         {"undefined": ["b"], "unreachable": ["z"]})
        self.assertEqual(pcg.grammar_lint({"origin": ["#hero.ed#", "[hero:#name#]#hero#"], "name": "x", "q": "#never"}, "origin"),
                         {"undefined": [], "unreachable": ["q"], "used_before_saved": ["hero"], "ignored_modifiers": ["ed"], "never_closed": ["q"]})

    def test_inkwalk(self):
        node, walk = shutil.which("node"), os.path.join(SK, "scripts", "inkwalk.mjs")
        if not node:
            self.skipTest("no node")
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([node, walk, "a.ink", "b.json"], cwd=tmp, capture_output=True, text=True)
            self.assertEqual((r.returncode, "npm i inkjs" in r.stderr), (2, True))
            where = os.environ.get("INKJS_DIR")  # a folder in which `npm i inkjs` was run
            if not where:
                self.skipTest("INKJS_DIR is not set")
            ink, out = os.path.join(tmp, "a.ink"), os.path.join(tmp, "a.json")
            with open(os.path.join(tmp, "far.ink"), "w", encoding="utf-8") as h:
                h.write("== far\n* [fall] You fall.\n* [round] -> round\n* [end] -> END\n== round\n-> round2\n== round2\n-> round\n")
            with open(ink, "w", encoding="utf-8") as h:
                h.write("INCLUDE far.ink\n-> hub\n== hub\n+ [push] It wobbles. -> hub\n* [look] You look. -> hub\n+ [cellar] -> cellar\n"
                        "+ [out] -> far\n== cellar\n+ [feel] -> cellar\n")
            subprocess.run([node, walk, ink, out], cwd=where, check=True, capture_output=True)
            with open(out, encoding="utf-8") as h:
                st = pcg.dialogue_stats(json.load(h), loops_ok=True)
            said = "\n".join(st["rule_breaks"])
            self.assertEqual((st["endings"], st["loops"]), (["end"], ["hub#0", "hub#1"]))
            for part in ("leads to cellar#", "> the text runs out", "> text without end"):
                self.assertIn(part, said)

    def test_grammar_saves(self):
        def lines(g, n=60):
            return {pcg.expand(g, "origin", pcg.Rng(s, "grammar")) for s in range(n)}
        name = {"name": ["Ana", "Bo", "Cy"]}
        same = {n + " left. " + n + " came back." for n in name["name"]}
        story = {"story": "#hero# left. #hero# came back."}
        self.assertEqual(lines(dict(name, origin="#[hero:#name#]story#", **story)), same)  # for one tag
        self.assertEqual(lines(dict(name, origin="[hero:#name#]#story#", **story)), same)  # for the rest of the line
        self.assertEqual(lines(dict(name, origin="#[#setup#]story#", setup="[hero:#name#]", **story)), same)
        self.assertEqual(lines(dict(name, origin="[#setup#]#story#", setup="[hero:#name#]", **story)), same)
        self.assertEqual(lines({"origin": "[a-b:x][c:1,2]#a-b##c# #[a-b:y]a-b# #a-b#[a-b:POP] #a-b#", "a-b": "old"}), {"x1 y x old", "x2 y x old"})
        self.assertEqual(lines({"origin": r"\#fff \[a:b\] [c] [#d#] \n #[x:\#1]x#", "d": "e"}), {"#fff [a:b] [c] [e] \\n #1"})
        with contextlib.redirect_stderr(io.StringIO()) as err, tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "g.json")
            for text, said in (('{"origin": "#hero#"}', "no symbol 'hero'"), ('{"origin": "a #b"}', "never closed"),
                               ('[1]', "JSON object"), ('{"origin": null}', "list of texts"), ('{"origin": []}', "list of texts"),
                               ('{"origin": ["#n#"], "n": [1, 2]}', "'n' with a list")):
                with open(f, "w", encoding="utf-8") as h:
                    h.write(text)
                with self.assertRaises(SystemExit):
                    pcg.main(["grammar", f])
                self.assertIn(said, err.getvalue())
            with open(f, "w", encoding="utf-8") as h:
                h.write('{"start": "#a#", "a": "x", "notes": 3}')
            with contextlib.redirect_stdout(io.StringIO()) as out:
                pcg.main(["grammar", f, "--lint"])
                pcg.main(["grammar", f, "--origin", "start", "-n", "1"])
        lint, line = out.getvalue().splitlines()
        self.assertEqual(json.loads(lint), {"undefined": ["origin"], "unreachable": ["a", "start"], "not_a_list_of_texts": ["notes"]})
        self.assertEqual(line, "x")

    def test_markov_excludes_training(self):
        words = open(os.path.join(SK, "examples", "names.txt")).read().split()
        names, _ = pcg.markov_names(words, 8, 2, "m")
        self.assertTrue(names)
        self.assertFalse(set(names) & set(words))

    def test_cli_determinism(self):
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "determinism", "bsp", "--seed", "4"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)



class TestAdditions020(unittest.TestCase):
    def test_new_noise_bounded_and_seeded(self):
        for fn in (pcg.worley, pcg.simplex):
            vals = [fn("s", i * 0.37, j * 0.29) for i in range(40) for j in range(40)]
            self.assertTrue(all(-1.2 <= v <= 1.2 for v in vals), fn.__name__)
            self.assertEqual(vals, [fn("s", i * 0.37, j * 0.29) for i in range(40) for j in range(40)])
            self.assertNotEqual(vals, [fn("t", i * 0.37, j * 0.29) for i in range(40) for j in range(40)])

    def test_chunk_order_independent(self):
        for kind in pcg.NOISE_KINDS:
            self.assertTrue(pcg.chunk_check("c", kind, 6, 3)["order_independent"], kind)

    def test_room_graph_connected_with_loops(self):
        for s in range(1, 11):
            r = pcg.room_graph(s, 100, 60, 14, 0.2)
            n = len(r["rooms"])
            self.assertEqual(len(r["mst"]), n - 1, s)
            self.assertEqual(r["cycles"], len(r["extra"]))
            self.assertFalse(set(r["mst"]) & set(r["extra"]))

    def test_delaunay_square(self):
        e = pcg.delaunay([(0, 0), (1, 0), (0, 1), (1, 1.1)])
        self.assertEqual(len(e), 5)

    def test_keylock(self):
        self.assertEqual(pcg.keylock(["S.a#E", ".#.A.", "....."]), {"solvable": True, "steps": 6, "keys_used": ["a"]})
        self.assertFalse(pcg.keylock(["S.#.E", "###A#", "a...."])["solvable"])
        self.assertTrue(pcg.keylock(["S.#.E", "#.#A#", "a...."])["solvable"])

    def test_erosion_moves_material_deterministically(self):
        a, b = pcg.heightmap("e", 32), pcg.heightmap("e", 32)
        ma, mb = pcg.erode(a, "e", 500), pcg.erode(b, "e", 500)
        self.assertGreater(ma, 0)
        self.assertEqual(a, b)
        self.assertEqual(ma, mb)

    def test_diversity(self):
        self.assertEqual(pcg.diversity(["ab", "ab"]), 0.0)
        self.assertEqual(pcg.diversity([["ab"], ["ba"]]), 1.0)

    def test_range_default_output_unchanged_without_flags(self):
        out = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "range", "cave", "--seeds", "5"],
                             capture_output=True, text=True).stdout
        self.assertNotIn("diversity", out)
        self.assertNotIn("heatmap", out)


class TestRegionsAndPaths(unittest.TestCase):
    def test_thermal_conserves_mass_and_flattens(self):
        hm = [[0.0] * 5 for _ in range(5)]
        hm[2][2] = 1.0
        moved = pcg.thermal(hm, 20, talus=0.05)
        self.assertGreater(moved, 0)
        self.assertAlmostEqual(sum(map(sum, hm)), 1.0, places=9)
        self.assertLess(hm[2][2], 1.0)

    def test_voronoi_lloyd_evens_cells(self):
        g0, _, a = pcg.voronoi("v", 60, 40, 12, 0)
        g1, _, b = pcg.voronoi("v", 60, 40, 12, 3)
        self.assertEqual(pcg.voronoi("v", 60, 40, 12, 3)[0], g1)
        self.assertLess(b["area_cv"], a["area_cv"])
        self.assertEqual(len({v for r in g0 for v in r}), 12)

    def test_astar_costs(self):
        g = ["S~~~G", ".....", "....."]
        c, p = pcg.astar(g, (0, 0), (4, 0), {"~": 5})
        self.assertEqual(c, 6)
        self.assertEqual(len(p) - 1, 6)
        self.assertEqual(pcg.astar(g, (0, 0), (4, 0))[0], 4)
        self.assertIsNone(pcg.astar(["S#G"], (0, 0), (2, 0))[0])

    def test_room_metrics(self):
        g = {"rooms": [(0, 0)] * 4, "edges": [(0, 1), (1, 2), (2, 3), (0, 2)], "cycles": 1}
        m = pcg.room_metrics(g)
        self.assertEqual((m["depth"], m["dead_ends"], m["edges"]), (2, 1, 4))
        r = pcg.room_metrics(pcg.room_graph("7", 100, 60, 14))
        self.assertEqual(r, pcg.room_metrics(pcg.room_graph("7", 100, 60, 14)))
        self.assertEqual(r["edges"], r["rooms"] - 1 + r["cycles"])


GOLDEN_MELODY = "7229d9de5480bcb2"  # pcg.melody(7, pcg.chords(7))

GOLDEN_48x24 = {  # seeds 1 and 2; a moved hash means a seeded output changed: bump the minor version and say so
    'cave': ['7033f9006ae7d213', 'bd63f0f14937b3e7'], 'bsp': ['b4077de96f9e3742', 'efc2b774bc4cc12f'],
    'walk': ['e5eff9eef1a65f02', '1cac276652b8f998'], 'maze': ['44d3a79dd661cb94', 'dbd87727a5773b9e'],
    'prim': ['c3d6ce0d6a37e2b3', 'd225a15cd0e44b62'], 'dla': ['7b39ab0913f252d7', '8f7698bf2f02acc4'],
    'spacecol': ['1af609a047e11d9c', '89ff271ec4349c3c'], 'rogue': ['00dd4cb5c83d7489', '034e0fcd415f9344'],
    'sieve': ['bbc73df3d532d244', '73e4433c57bf9fa6'], 'ruin': ['5b219bd5444ae6bb', '9762baad6874a414'],
    'lockkey': ['0c500d2290aa26cc', 'fdc13d547774d481'], 'cyclic': ['9f2c0dbc7f60ca2f', '6671ab4e158de165'],
    'mission': ['31c746dfb0ddae66', 'ea985a4b4f39374b'],
    'herringbone': ['532229a27eddc71e', '6b481fbd9b2b7649'],
    'floorplan': ['4e1c5eff699cf94a', '246f604179be3da5'], 'prefab': ['399d7e58559d272d', 'bf05cd362bd89a8c'],
}


class TestHerringbone(unittest.TestCase):
    def test_connected_and_varied(self):
        outs = set()
        for s in range(1, 13):
            g = pcg.herringbone(s, 60, 30)
            m = pcg.grid_metrics(g)
            self.assertEqual(m["regions"], 1, s)
            self.assertGreater(m["floor_share"], 0.12, s)
            outs.add(tuple(g))
        self.assertEqual(len(outs), 12)

    def test_tile_doors_follow_signature(self):
        for kind in ("H", "V"):
            for sig in range(64):
                t = pcg._hbw_tile(5, kind, sig, 0, 6)
                self.assertEqual(t, pcg._hbw_tile(5, kind, sig, 0, 6))
                for bit, (dx, dy) in enumerate([(3, 0), (9, 0), (3, 5), (9, 5), (0, 3), (11, 3)] if kind == "H"
                                               else [(3, 0), (3, 11), (0, 3), (0, 9), (5, 3), (5, 9)]):
                    self.assertEqual(t[dy][dx] == pcg.FLOOR, bool(sig >> bit & 1), (kind, sig, bit))

    def test_layout_tiles_plane(self):
        # (u - v) mod 4: 0,1 horizontal brick; 3 (and the cell below, 2) vertical: each unit cell once
        cover = {}
        for v in range(-3, 9):
            for u in range(-3, 9):
                d = (u - v) % 4
                for c in ([(u, v), (u + 1, v)] if d == 0 else [(u, v), (u, v + 1)] if d == 3 else []):
                    cover[c] = cover.get(c, 0) + 1
        self.assertTrue(all(cover[(u, v)] == 1 for u in range(0, 6) for v in range(0, 6)))


class TestGolden(unittest.TestCase):
    def test_every_generator_pinned(self):
        self.assertEqual(sorted(GOLDEN_48x24), sorted(pcg.GENERATORS), "pin new generators in GOLDEN_48x24")
        for name, want in GOLDEN_48x24.items():
            got = [h(pcg.GENERATORS[name](s, 48, 24)) for s in (1, 2)]
            self.assertEqual(got, want, name)

    def test_populate_golden(self):
        self.assertEqual(h(pcg.populate(1, pcg.rogue(1, 60, 30))[0]), "c36a1bcdfed8796b")


class TestPrefab(unittest.TestCase):
    def test_range_connected_no_overlap(self):
        res = pcg.prefab_range(25, 60, 30)
        self.assertEqual(res["rule_breaks"], 0)
        self.assertEqual(res["disconnected"], 0)
        self.assertGreater(res["overlap_rejections"], 0)
        self.assertEqual(res["distinct"], 25)

    def test_rotations_and_sockets(self):
        r = pcg.prefab_rotate(["#+#", "#.#", "#.#"])
        self.assertEqual(r, ["###", "..+", "###"])
        self.assertEqual([d for _, _, d in pcg.prefab_sockets(r)], [(1, 0)])
        self.assertEqual(len(pcg.prefab_variants([["###", "+.+", "###"]])), 2)

    def test_stats_catch_tamper(self):
        g, info = pcg.prefab_stitch(4, 60, 30)
        i, ox, oy, rows = info["placed"][1]
        y = next(y for y, r in enumerate(rows) if "." in r)
        x = rows[y].index(".")
        g = list(g)
        g[oy + y] = g[oy + y][:ox + x] + "#" + g[oy + y][ox + x + 1:]
        self.assertGreater(pcg.prefab_stats(g, info)["rule_breaks"], 0)

    def test_custom_file_and_cli(self):
        import tempfile
        f = os.path.join(tempfile.mkdtemp(), "p.txt")
        with open(f, "w") as fh:
            fh.write("#+#\n+.+\n#+#\n\n#####\n+...+\n#####\n")
        exe = [sys.executable, os.path.join(SK, "scripts", "pcg.py"), "prefab"]
        r = subprocess.run(exe + ["--prefabs", f, "--range", "10", "--width", "40", "--height", "20"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["rule_breaks"], 0)
        with open(f, "w") as fh:
            fh.write("###\n#.#\n###\n")
        r = subprocess.run(exe + ["--prefabs", f], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("door socket", r.stderr)


class TestPopulate(unittest.TestCase):
    def test_deterministic_and_counts(self):
        g = pcg.sieve(4, 60, 30)
        a, sa = pcg.populate(7, g)
        b, sb = pcg.populate(7, g)
        self.assertEqual((a, sa), (b, sb))
        self.assertEqual((sa["enemies"], sa["treasure"], sa["spawns"]), (8, 4, 2))
        self.assertNotEqual(a, pcg.populate(8, g)[0])
        # only plain floor changed, walls and connectivity untouched
        for ra, rg in zip(a, g):
            for ca, cg in zip(ra, rg):
                self.assertTrue(ca == cg or (cg == "." and ca in "mP$"))
        self.assertEqual(pcg.grid_metrics(a)["regions"], 1)

    def test_pacing_and_safe_radius(self):
        far, flat = 0, 0
        for s in range(1, 21):
            g = pcg.cave(s, 60, 30)
            st = pcg.populate(s, g)[1]
            self.assertGreaterEqual(st["min_enemy_depth"], 0.15)
            far += st["enemy_thirds"][2]
            flat += pcg.populate(s, g, ramp=0, safe=0)[1]["enemy_thirds"][2]
        self.assertGreater(far, flat)  # ramp pushes enemies deeper

    def test_keeps_existing_start(self):
        g = pcg.lockkey(3, 61, 33)
        st = pcg.populate(1, g)[1]
        self.assertEqual(g[st["start"][1]][st["start"][0]], "S")

    def test_cli_range(self):
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "populate", "--gen", "bsp",
                            "--range", "5"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["enemies_placed_min"], 8)


class TestPopulateMaps(unittest.TestCase):
    def test_prefab_populate_reachable(self):
        for sd in (1, 2, 3):
            g = pcg.prefab(sd, 60, 30)
            out, st = pcg.populate(sd, g)
            chk = pcg.populate_stats(g, out)
            self.assertEqual(chk["rule_breaks"], [])
            self.assertGreater(chk["items"], 0)

    def test_populate_stats_catches_walled_item(self):
        g = ["#####", "#S.##", "###.#", "#####"]
        bad = ["#####", "#S.##", "###m#", "#####"]
        self.assertEqual(pcg.populate_stats(g, bad)["unreachable"], 1)
        self.assertTrue(pcg.populate_stats(g, ["#####", "#Sm##", "###.#", "##m##"])["rule_breaks"])

    def test_sokoban_populate_keeps_pushes(self):
        lvl = pcg.sokoban(3)
        a = pcg.sokoban_populate(3, lvl)
        self.assertEqual(a, pcg.sokoban_populate(3, lvl))
        self.assertEqual(a["pushes"], lvl["pushes"])
        self.assertEqual(len(a["items"]["m"]), 2)
        self.assertEqual(pcg.sokoban_populate_stats(a)["rule_breaks"], [])
        # an enemy dropped on the player's only route must be caught
        rows = [list(r) for r in a["rows"]]
        x, y = map(int, a["solution"][0][:-1].split(","))
        dx, dy = {d[2]: d[:2] for d in pcg.SOKO_DIRS}[a["solution"][0][-1]]
        rows[y - dy][x - dx] = "m"
        b = dict(a, rows=["".join(r) for r in rows])
        self.assertTrue(pcg.sokoban_populate_stats(b)["rule_breaks"])


class TestPatrol(unittest.TestCase):
    def test_deterministic_looped_on_floor(self):
        g, _ = pcg.populate(5, pcg.cave(5, 60, 30))
        ra, sa = pcg.patrol(5, g)
        self.assertEqual((ra, sa), pcg.patrol(5, g))
        self.assertNotEqual(ra, pcg.patrol(6, g)[0])
        self.assertEqual(sa["routes"], 8)
        for r in ra:
            self.assertEqual(g[r[0][1]][r[0][0]], "m")
            self.assertEqual(r[0], r[-1])  # loop closes at the post
            for a_, b_ in zip(r, r[1:]):
                self.assertEqual(abs(a_[0] - b_[0]) + abs(a_[1] - b_[1]), 1)
                self.assertNotEqual(g[b_[1]][b_[0]], "#")

    def test_range_keeps_checkpoints_safe(self):
        for s in range(1, 21):
            g, _ = pcg.populate(s, pcg.bsp(s, 60, 30))
            st = pcg.patrol(s, g, points=3, leash=8)[1]
            self.assertEqual(st["safe_intrusions"], 0, s)
            self.assertEqual(st["static"], 0, s)
            self.assertGreaterEqual(st["loop_len_p50"], 8, s)

    def test_populate_unchanged_and_cli(self):
        self.assertEqual(h(pcg.populate(1, pcg.rogue(1, 60, 30))[0]), "c36a1bcdfed8796b")
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "populate", "--gen", "cave",
                            "--seed", "3", "--patrol", "3"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        st = json.loads(r.stdout)
        self.assertEqual(len(st["routes"]), st["patrol"]["routes"])
        self.assertIn(",", r.stderr)

    def test_roads_deterministic_and_valid(self):
        a, ha, sa = pcg.roads(4, 80, 50)
        b, hb, sb = pcg.roads(4, 80, 50)
        self.assertEqual(a, b)
        self.assertEqual(sa, sb)
        self.assertNotEqual(a, pcg.roads(5, 80, 50)[0])
        self.assertTrue(set("".join(a)) <= set("~w.=HT"))
        self.assertEqual(sa["towns"], "".join(a).count("T"))

    def test_roads_range(self):
        bridges = 0
        for s in range(1, 13):
            g, hts, st = pcg.roads(s, 96, 64)
            self.assertTrue(st["connected"], s)
            self.assertEqual(st["unlinked"], 0, s)
            self.assertGreaterEqual(st["towns"], 5, s)
            self.assertLess(st["grade_mean"], st["straight_grade_mean"], s)
            bridges += st["bridges"]
        self.assertGreater(bridges, 0)
        flat = pcg.roads(2, 96, 64, slope=0)[2]
        steep = pcg.roads(2, 96, 64, slope=200)[2]
        self.assertLessEqual(steep["grade_mean"], flat["grade_mean"])
        cheap = sum(pcg.roads(s, 96, 64, bridge=0.5)[2]["bridges"] for s in range(1, 7))
        dear = sum(pcg.roads(s, 96, 64, bridge=50)[2]["bridges"] for s in range(1, 7))
        self.assertLessEqual(dear, cheap)

    def test_roads_cli_range(self):
        r = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "roads", "--range", "4"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        st = json.loads(r.stdout)
        self.assertEqual(st["connected_share"], 1.0)
        self.assertGreater(st["diversity"], 0.2)


class TestAutotile(unittest.TestCase):
    def test_blob47_set(self):
        self.assertEqual(len(pcg.BLOB47), 47)
        self.assertEqual(pcg.BLOB47[0], 0)
        self.assertEqual(pcg.BLOB47[-1], 255)
        for m in range(256):
            self.assertIn(pcg.blob_reduce(m), pcg.BLOB_INDEX)
        # a lone corner never survives without both edges
        self.assertEqual(pcg.blob_reduce(2), 0)
        self.assertEqual(pcg.blob_reduce(1 | 2 | 4), 7)

    def test_small_cases(self):
        t, st = pcg.autotile(["...", ".#.", "..."])
        self.assertEqual(t[1][1], pcg.BLOB_INDEX[0])
        self.assertEqual(st["solid"], 1)
        t, st = pcg.autotile(["###"] * 3, edge=True)
        self.assertEqual({i for r in t for i in r}, {46})
        t, st = pcg.autotile(["###"] * 3, edge=False)
        self.assertEqual(t[1][1], 46)
        self.assertEqual(pcg.BLOB47[t[0][0]], 4 | 8 | 16)
        self.assertEqual(st["rule_breaks"], 0)

    def test_generators_consistent(self):
        used = set()
        for gen in ("cave", "walk", "sieve", "ruin", "bsp", "maze"):
            for sd in (1, 2, 3):
                t, st = pcg.autotile(pcg.GENERATORS[gen](sd, 48, 24))
                self.assertEqual(st["rule_breaks"], 0, (gen, sd))
                self.assertEqual(pcg.autotile_stats(t)["hist"], st["hist"])
                used |= {int(k) for k in st["hist"]}
        self.assertGreaterEqual(len(used), 40)

    def test_stats_catch_tamper(self):
        t, _ = pcg.autotile(pcg.GENERATORS["cave"](2, 40, 20))
        y, x = next((y, x) for y, r in enumerate(t) for x, i in enumerate(r) if i == 46)
        t[y][x] = 0
        self.assertGreater(pcg.autotile_stats(t)["rule_breaks"], 0)

    def test_wang_edge(self):
        t, st = pcg.wang_edge(["...", ".#.", "..."])
        self.assertEqual(t[1][1], 0)
        t, st = pcg.wang_edge([".#.", "###", ".#."], edge=False)
        self.assertEqual(t[1][1], 15)
        self.assertEqual(t[0][1], 4)
        used = set()
        for gen in ("cave", "ruin", "maze"):
            for sd in (1, 2, 3):
                t, st = pcg.wang_edge(pcg.GENERATORS[gen](sd, 48, 24))
                self.assertEqual(st["rule_breaks"], 0, (gen, sd))
                used |= {i for r in t for i in r if i >= 0}
        self.assertEqual(len(used), 16)
        t[0][0] ^= 2
        self.assertGreater(pcg.wang_edge_stats(t)["rule_breaks"], 0)

    def test_wang_corner_terrains(self):
        g = ["~~~..^^", "~~...^^", "~....^#", "~~..^##"]
        t, st = pcg.wang_corner(g, ["~", ".", "^#"])
        self.assertEqual((len(t), len(t[0])), (5, 8))
        self.assertEqual(st["rule_breaks"], 0)
        self.assertEqual(st["transitions"], {"0-1": 8, "1-2": 6})
        self.assertEqual(pcg.corner_layer((0, 1, 2, 2), 2), 4 | 8)
        # every vertex tile agrees with all four neighbours on shared corners
        for gen in ("cave", "sieve"):
            for sd in (1, 2):
                t, st = pcg.wang_corner(pcg.GENERATORS[gen](sd, 40, 20))
                self.assertEqual(st["rule_breaks"], 0)
                self.assertLessEqual(st["distinct"], 16)
        a, b, c, d = t[3][3]
        t[3][3] = (1 - a, b, c, d)
        self.assertGreater(pcg.wang_corner_stats(t)["rule_breaks"], 0)

    def test_wang_cli(self):
        exe = [sys.executable, os.path.join(SK, "scripts", "pcg.py"), "autotile"]
        for st in ("16", "corner"):
            r = subprocess.run(exe + ["--gen", "cave", "--set", st, "--range", "3"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)["rule_breaks"], 0)

    def test_golden(self):
        t, _ = pcg.autotile(pcg.GENERATORS["ruin"](7, 48, 24))
        h = hashlib.sha256("\n".join(pcg.autotile_text(t)).encode()).hexdigest()[:16]
        self.assertEqual(h, "e7be74ef152298d6")

    def test_cli(self):
        exe = [sys.executable, os.path.join(SK, "scripts", "pcg.py"), "autotile"]
        r = subprocess.run(exe + ["--gen", "walk", "--range", "5"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["rule_breaks"], 0)
        r = subprocess.run(exe, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("grid file or --gen", r.stderr)
        r = subprocess.run(exe + ["no_such_grid.txt"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


def _spacecol_naive(seed, w, h, attractors=0, step=1, kill=2, radius=0):
    """Reference: full rescan of every node for every attractor each round."""
    rng = pcg.Rng(seed, "spacecol")
    g = [[pcg.WALL] * w for _ in range(h)]
    n = attractors or max(4, (w - 2) * (h - 2) // 12)
    radius = radius or max(w, h)
    pts = [(1 + rng.below(w - 2), 1 + rng.below(h - 3)) for _ in range(n)]
    nodes = [(w // 2, h - 2)]
    g[h - 2][w // 2] = pcg.FLOOR
    r2, k2 = radius * radius + 1, kill * kill
    pts = [p for p in pts if (nodes[0][0] - p[0]) ** 2 + (nodes[0][1] - p[1]) ** 2 > k2]
    for _ in range(w * h):
        if not pts:
            break
        pull = {}
        for p in pts:
            best, bd = None, r2
            for i, (nx, ny) in enumerate(nodes):
                d = (nx - p[0]) ** 2 + (ny - p[1]) ** 2
                if d < bd:
                    best, bd = i, d
            if best is not None:
                pull.setdefault(best, []).append(p)
        if not pull:
            break
        first = len(nodes)
        for i in sorted(pull):
            nx, ny = nodes[i]
            sx = sum(p[0] - nx for p in pull[i])
            sy = sum(p[1] - ny for p in pull[i])
            if abs(sx) >= abs(sy):
                cand = (nx + (step if sx > 0 else -step if sx < 0 else 0), ny)
            else:
                cand = (nx, ny + (step if sy > 0 else -step))
            cx, cy = min(w - 2, max(1, cand[0])), min(h - 2, max(1, cand[1]))
            if g[cy][cx] != pcg.FLOOR:
                g[cy][cx] = pcg.FLOOR
                nodes.append((cx, cy))
        if len(nodes) == first:
            break
        pts = [p for p in pts if all((nx - p[0]) ** 2 + (ny - p[1]) ** 2 > k2 for nx, ny in nodes[first:])]
    return ["".join(r) for r in g]


class TestSpacecolFast(unittest.TestCase):
    def test_matches_naive_rescan(self):
        for w, h in ((5, 5), (20, 10), (41, 23), (64, 40)):
            for seed in (1, 2, 3):
                for kw in ({}, {"kill": 1}, {"radius": 6}, {"step": 2, "attractors": 40}):
                    self.assertEqual(pcg.spacecol(seed, w, h, **kw), _spacecol_naive(seed, w, h, **kw), (w, h, seed, kw))


class TestNonogram(unittest.TestCase):
    def test_line_solver(self):
        self.assertEqual(pcg.nono_line([3], [-1] * 4), [-1, 1, 1, -1])
        self.assertEqual(pcg.nono_line([1, 1], [-1] * 3), [1, 0, 1])
        self.assertEqual(pcg.nono_line([], [-1, -1]), [0, 0])
        self.assertIsNone(pcg.nono_line([2], [1, 0, 1]))

    def test_count_matches_brute_force(self):
        import itertools
        rng = pcg.Rng(7)
        for _ in range(25):
            w, h = 3 + rng.below(2), 3 + rng.below(2)
            sol = [[rng.below(2) for _ in range(w)] for _ in range(h)]
            rows, cols = pcg.nono_clues(sol)
            brute = 0
            for bits in itertools.product((0, 1), repeat=w * h):
                g = [list(bits[y * w:(y + 1) * w]) for y in range(h)]
                if pcg.nono_clues(g) == (rows, cols):
                    brute += 1
            n, _, done = pcg.nono_count(rows, cols, cap=99)
            self.assertTrue(done)
            self.assertEqual(n, brute)

    def test_ambiguous_detected(self):
        n, _, _ = pcg.nono_count([[1], [1]], [[1], [1]], 5)
        self.assertEqual(n, 2)

    def test_generator_unique_and_deterministic(self):
        for seed in (1, 2, 3):
            for kw in ({}, {"smooth": 0}, {"sym": True, "w": 12, "h": 9}):
                p1 = pcg.nonogram(seed, **kw)
                self.assertEqual(p1, pcg.nonogram(seed, **kw))
                st = pcg.nonogram_stats(p1)
                self.assertEqual(st["rule_breaks"], [], (seed, kw))
                self.assertEqual(st["solutions"], 1)
        p = pcg.nonogram(1)
        bad = dict(p, rows=[[9]] + p["rows"][1:])
        self.assertTrue(pcg.nonogram_stats(bad)["rule_breaks"])


class TestPlatform(unittest.TestCase):
    def test_deterministic_and_valid(self):
        for sd in range(1, 21):
            a = pcg.platform(sd)
            self.assertEqual(a, pcg.platform(sd))
            self.assertEqual(pcg.platform_stats(a)["rule_breaks"], [])

    def test_harsh_physics_falls_back_to_cleared_rooms(self):
        cleared = 0
        for sd in range(1, 21):
            lv = pcg.platform(sd, jump=1, reach=1, chunks=8)
            self.assertEqual(pcg.platform_stats(lv)["rule_breaks"], [])
            cleared += lv["cleared"]
        self.assertGreater(cleared, 0)

    def test_checker_rejects_a_wall(self):
        rows = ["#######", "#S.#.E#", "#..#..#", "#######"]
        lv = {"rows": rows, "path": [[0, 0]], "room": [7, 3], "jump": 1, "reach": 2}
        self.assertIn("E unreachable", pcg.platform_stats(lv)["rule_breaks"])
        rows[1] = "#S...E#"
        rows[2] = "#######"
        self.assertNotIn("E unreachable", pcg.platform_stats(dict(lv, rows=rows))["rule_breaks"])

    def test_jump_height(self):
        g = [list(r) for r in ["#####", "#...#", "#...#", "#..##", "#..##", "#####"]]
        self.assertNotIn((3, 2), pcg.plat_reach(g, (1, 4), jump=1, reach=3))
        self.assertIn((3, 2), pcg.plat_reach(g, (1, 4), jump=2, reach=3))

    def test_small_grids_and_errors(self):
        for rooms in ((1, 1), (3, 1), (1, 4)):
            lv = pcg.platform(3, rooms[0], rooms[1])
            self.assertEqual(pcg.platform_stats(lv)["rule_breaks"], [])
        self.assertRaises(ValueError, pcg.platform, 1, 2, 2, 6, 8)


class TestModuleHygiene(unittest.TestCase):
    def test_no_duplicate_top_level_defs(self):
        # a second def with the same name silently replaces the first (racetrack's _seg_cross broke streets)
        import ast, collections
        src = open(pcg.__file__, encoding="utf-8").read()
        names = [n.name for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        dup = [k for k, v in collections.Counter(names).items() if v > 1]
        self.assertEqual(dup, [])


class TestConstellation(unittest.TestCase):
    def test_deterministic_valid(self):
        self.assertEqual(pcg.constellation(7), pcg.constellation(7))
        self.assertNotEqual(pcg.constellation(7)["constellations"], pcg.constellation(8)["constellations"])
        loops = 0
        for sd in range(1, 16):
            sky = pcg.constellation(sd)
            st = pcg.constellation_stats(sky)
            self.assertEqual(st["rule_breaks"], [], sd)
            self.assertGreaterEqual(st["constellations"], 5)
            self.assertLessEqual(st["size_max"], 10)
            self.assertLess(abs(st["mag_slope"] - 0.6), 0.15)
            loops += st["loops"]
            for c in sky["constellations"]:
                self.assertNotIn(c["name"].lower(), pcg.CON_SEED_NAMES)
                self.assertTrue(c["myth"].startswith(c["name"]))
        self.assertGreater(loops, 0)

    def test_checker_catches_breaks(self):
        st = [{"id": i, "x": x, "y": y, "mag": 1.0} for i, (x, y) in enumerate([(0, 0), (10, 10), (10, 0), (0, 10)])]
        bad = {"w": 10, "h": 10, "limit": 4, "mmin": -1, "mmax": 6, "stars": st, "constellations": [
            {"name": "A", "stars": [0, 1], "lines": [[0, 1]]}, {"name": "a", "stars": [2, 3, 1], "lines": [[2, 3]]}]}
        br = " | ".join(pcg.constellation_stats(bad)["rule_breaks"])
        for want in ("duplicate name", "lines cross", "star 1 in", "not one connected"):
            self.assertIn(want, br)

    def test_bad_args(self):
        with self.assertRaises(ValueError):
            pcg.constellation(1, limit=9)


class TestCrossword(unittest.TestCase):
    def test_deterministic_valid(self):
        self.assertEqual(pcg.crossword(7), pcg.crossword(7))
        self.assertNotEqual(pcg.crossword(7)["grid"], pcg.crossword(8)["grid"])
        for sd in range(1, 9):
            for kw in ({}, {"size": 7, "extra": 2}):
                puz = pcg.crossword(sd, **kw)
                self.assertIsNotNone(puz, (sd, kw))
                st = pcg.crossword_stats(puz)
                self.assertEqual(st["rule_breaks"], [], (sd, kw))
                self.assertGreaterEqual(st["fill_score"], 1.5)
                words = [e["word"] for e in puz["words"]]
                self.assertEqual(len(words), len(set(words)))

    def test_fill_matches_brute_force_on_tiny(self):
        # 3x3 open grid, brute force over every row triple agrees with the search (rows and columns all different words)
        wl = {w: 2 for w in ("cat", "ape", "tea", "act", "pet", "ate")}
        rows, _ = pcg.cw_fill(pcg.Rng(1), ["...", "...", "..."], wl, 5000)
        import itertools
        sols = [r for r in itertools.permutations(wl, 3)
                if all("".join(x[i] for x in r) in wl for i in range(3)) and len(set(r) | {"".join(x[i] for x in r) for i in range(3)}) == 6]
        if sols:
            self.assertIsNotNone(rows)
            self.assertIn(tuple(rows), sols)
        else:
            self.assertIsNone(rows)

    def test_checker_catches_breaks(self):
        bad = {"grid": ["cat#", "a#ox", "tea.", "#zzz"], "min_len": 3}
        br = " | ".join(pcg.crossword_stats(bad)["rule_breaks"])
        for want in ("not 180-degree symmetric", "shorter than 3", "not a word"):
            self.assertIn(want, br)
        dup = {"grid": ["cat", "a.a", "cat"], "min_len": 3}
        self.assertIn("used twice", " | ".join(pcg.crossword_stats(dup)["rule_breaks"]))

    def test_blocks_symmetric_runs(self):
        for sd in range(1, 6):
            g = pcg.cw_blocks(pcg.Rng(sd), 9, 3, 5, 1)
            self.assertTrue(pcg.cw_runs_ok(g, 3, 5))
            self.assertTrue(pcg.cw_connected(g))
            self.assertEqual(g, [r[::-1] for r in g[::-1]])

    def test_13x13_fills(self):
        # 2026-12-20: 50/50 seeds fill at 13x13 with the default 20 tries (40% need 2-7 pattern retries)
        for sd in (1, 2, 3, 6, 7):
            puz = pcg.crossword(sd, 13)
            self.assertIsNotNone(puz, sd)
            self.assertEqual(pcg.crossword_stats(puz)["rule_breaks"], [], sd)

    def test_bad_args(self):
        with self.assertRaises(ValueError):
            pcg.crossword(1, max_len=8)


class TestGolf(unittest.TestCase):
    def test_deterministic_valid_par_bands(self):
        self.assertEqual(pcg.golf_hole(7), pcg.golf_hole(7))
        self.assertNotEqual(pcg.golf_hole(7)["grid"], pcg.golf_hole(8)["grid"])
        for par in (0, 3, 4, 5):
            for sd in range(1, 13):
                h = pcg.golf_hole(sd, par=par)
                st = pcg.golf_stats(h)
                self.assertEqual(st["rule_breaks"], [], (sd, par))
                self.assertLessEqual(st["shots_to_green"], h["par"] - 2)
                if par:
                    self.assertEqual(h["par"], par)

    def test_par_from_yards(self):
        self.assertEqual([pcg.golf_par(y) for y in (150, 250, 251, 470, 471, 600)], [3, 3, 4, 4, 5, 5])

    def test_checker_catches_blocked_green_and_bad_par(self):
        h = pcg.golf_hole(3, par=4)
        walled = dict(h, grid=[r if i < 10 or i > 40 else "~" * len(r) for i, r in enumerate(h["grid"])])
        self.assertTrue(any("unreachable" in b or "regulation" in b for b in pcg.golf_stats(walled)["rule_breaks"]))
        self.assertTrue(any("does not match" in b for b in pcg.golf_stats(dict(h, yards=150))["rule_breaks"]))
        nocup = dict(h, grid=[r.replace("o", "g") for r in h["grid"]])
        self.assertIn("0 cups, need 1", pcg.golf_stats(nocup)["rule_breaks"])

    def test_course_par_72(self):
        c = pcg.golf_course(1)
        self.assertEqual((len(c["holes"]), c["par"]), (18, 72))
        pars = [h["par"] for h in c["holes"]]
        self.assertFalse(any(a == b == 3 for a, b in zip(pars, pars[1:])))
        self.assertRaises(ValueError, pcg.golf_course, 1, 19)
        self.assertRaises(ValueError, pcg.golf_hole, 1, 6)

    def test_golden_and_cli(self):
        h = pcg.golf_hole(3)
        self.assertEqual((h["par"], h["yards"], h["doglegs"]), (4, 362, 1))
        out = subprocess.run([sys.executable, os.path.join(SK, "scripts", "pcg.py"), "golf", "--range", "10"], capture_output=True, text=True)
        res = json.loads(out.stdout)
        self.assertEqual((res["rule_breaks"], res["distinct"]), (0, 10))


class TestRacetrack(unittest.TestCase):
    def test_deterministic_simple_valid(self):
        self.assertEqual(pcg.racetrack(7), pcg.racetrack(7))
        self.assertNotEqual(pcg.racetrack(7)["path"], pcg.racetrack(8)["path"])
        for kw in ({}, {"rough": 0.6, "points": 20}):
            for sd in range(1, 31):
                tr = pcg.racetrack(sd, **kw)
                st = pcg.racetrack_stats(tr)
                self.assertEqual(st["rule_breaks"], [], (sd, kw))
                self.assertGreaterEqual(st["corners"], 3)

    def test_checker_rejects_bad_loops(self):
        eight = {"w": 10, "h": 10, "path": [[0, 0], [10, 10], [10, 0], [0, 10]]}
        self.assertTrue(any("self-crossing" in b for b in pcg.racetrack_stats(eight)["rule_breaks"]))
        cw = {"w": 10, "h": 10, "path": [[0, 0], [0, 10], [10, 10], [10, 0]]}
        self.assertIn("not counter-clockwise", pcg.racetrack_stats(cw)["rule_breaks"])
        sq = {"w": 10, "h": 10, "path": [[0, 0], [5, 0], [10, 0], [10, 5], [10, 10], [5, 10], [0, 10], [0, 5]]}
        st = pcg.racetrack_stats(sq)
        self.assertEqual((st["rule_breaks"], st["corners"], st["left"], st["length"]), ([], 4, 4, 40.0))

    def test_bad_args(self):
        self.assertRaises(ValueError, pcg.racetrack, 1, 100, 60, 2)
        self.assertRaises(ValueError, pcg.racetrack, 1, 100, 60, 12, 5.0, 8.0, 100.0, 12, 1)


class TestPieces(unittest.TestCase):
    def test_deterministic_and_modes(self):
        for m in pcg.PIECE_MODES:
            a = pcg.pieces(5, 140, m)
            self.assertEqual(a, pcg.pieces(5, 140, m))
            self.assertEqual(len(a), 140)
            self.assertTrue(set(a) <= set(pcg.PIECES))
            if m.startswith("tgm"):
                self.assertIn(a[0], "IJLT")
        self.assertRaises(ValueError, pcg.pieces, 1, 5, "nope")

    def test_bag_bounds(self):
        for sd in range(1, 30):
            seq = pcg.pieces(sd, 700, "bag7")
            for i in range(0, 700, 7):
                self.assertEqual(sorted(seq[i:i + 7]), sorted(pcg.PIECES))
            st = pcg.piece_stats(seq)
            self.assertLessEqual(st["max_drought"], 12)
            self.assertLessEqual(st["longest_run"], 2)
            self.assertLessEqual(pcg.piece_stats(pcg.pieces(sd, 700, "bag14"))["max_drought"], 26)

    def test_stats_and_compare(self):
        st = pcg.piece_stats(list("IIIOSZSZ"))
        self.assertEqual((st["longest_run"], st["snake_run"], st["repeats"], st["drought"]["T"]), (3, 4, 2, 8))
        c = pcg.pieces_compare(10, 700)["modes"]
        self.assertLess(c["bag7"]["max_drought"], c["random"]["max_drought"])
        self.assertLess(c["tgm2"]["repeat_rate"], c["random"]["repeat_rate"])
        self.assertLess(c["tgm3"]["max_drought"], c["tgm1"]["max_drought"])


class TestStarBattle(unittest.TestCase):
    @staticmethod
    def brute(n, reg, s):
        """Every placement with s stars per row (non-touching within the row), checked on columns, regions, diagonals."""
        import itertools
        rows = [c for c in itertools.combinations(range(n), s) if all(b - a > 1 for a, b in zip(c, c[1:]))]
        count = 0
        for pick in itertools.product(rows, repeat=n):
            cells = [(x, y) for y, cb in enumerate(pick) for x in cb]
            if any(sum(1 for x, _ in cells if x == k) != s for k in range(n)):
                continue
            if any(abs(x1 - x2) <= 1 and y2 - y1 == 1 for x1, y1 in cells for x2, y2 in cells):
                continue
            regs = [reg[y * n + x] for x, y in cells]
            count += all(regs.count(r) == s for r in set(reg))
        return count

    def test_count_equals_brute_force(self):
        rng = pcg.Rng(3, "t")
        for _ in range(10):
            stars = pcg.star_layout(rng, 6, 1)
            reg = pcg.star_regions(rng, 6, 1, stars)
            sols, done = pcg.star_count(6, reg, 1, cap=500)
            self.assertTrue(done)
            self.assertEqual(len(sols), self.brute(6, reg, 1))
            self.assertIn(stars, sols)

    def test_generator_unique_and_deterministic(self):
        for kw in ({}, {"n": 6}, {"n": 10, "s": 2}):
            for seed in (1, 2):
                p1 = pcg.star_battle(seed, **kw)
                self.assertIsNotNone(p1)
                self.assertEqual(p1, pcg.star_battle(seed, **kw))
                self.assertEqual(pcg.star_stats(p1)["rule_breaks"], [])

    def test_golden(self):
        golden = hashlib.sha256(json.dumps(pcg.star_battle(7), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "d200de196179a792")

    def test_chunk_keeps_true_stars_whole(self):
        # region 0 is a row 0..3 with its true star at 0; cutting cell 1 must carry 2 and 3 along
        reg = [0, 0, 0, 0] + [1] * 12
        self.assertEqual(pcg._star_chunk(4, reg, 1, {0}), [1, 2, 3])
        self.assertEqual(pcg._star_chunk(4, reg, 3, {0}), [3])
        self.assertIsNone(pcg._star_chunk(4, reg, 1, {0, 3}))  # true stars on both sides of the cut

    def test_ten_by_ten_seeds_all_made(self):
        # before 0.103.0 1 in 5 seeds failed at 10x10 (repair stalled on articulation cells, 2-star pairing gave up)
        for seed in range(1, 9):
            p = pcg.star_battle(seed, 10, 1)
            self.assertIsNotNone(p, seed)
        for seed in range(1, 4):
            self.assertIsNotNone(pcg.star_battle(seed, 10, 2), seed)

    def test_checker_catches_bad_solution_and_range(self):
        p = pcg.star_battle(1)
        bad = json.loads(json.dumps(p))
        bad["solution"][0] += 1
        self.assertTrue(pcg.star_stats(bad)["rule_breaks"])
        r = pcg.star_range(6, 8, 1, 40)
        self.assertEqual((r["made"], r["rule_breaks"], r["distinct"]), (6, 0, 6))

    def test_cli_solve(self):
        import tempfile, subprocess
        p = pcg.star_battle(4)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(pcg.star_text(p, blank=True))
        r = subprocess.run([sys.executable, pcg.__file__, "starbattle", "--solve", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["solution"], p["solution"])


class TestHashi(unittest.TestCase):
    @staticmethod
    def brute(isl, need):
        """Every 0/1/2 assignment to the visible pairs that meets the sums, crosses nothing and is connected."""
        import itertools
        edges, cross = pcg.hashi_edges(isl)
        count = 0
        for v in itertools.product((0, 1, 2), repeat=len(edges)):
            if any(v[a] and v[b] for a, b in cross):
                continue
            sums = [0] * len(isl)
            for (i, j), k in zip(edges, v):
                sums[i] += k; sums[j] += k
            if sums != need:
                continue
            seen, todo = {0}, [0]
            while todo:
                i = todo.pop()
                for (a, b), k in zip(edges, v):
                    if k and i in (a, b) and a + b - i not in seen:
                        seen.add(a + b - i); todo.append(a + b - i)
            count += len(seen) == len(isl)
        return count

    def test_count_equals_brute_force(self):
        rng = pcg.Rng(5, "t")
        for _ in range(12):
            isl, br = pcg.hashi_grow(rng, 6, 6, 6)
            need = [0] * len(isl)
            for (a, b), k in br.items():
                need[a] += k; need[b] += k
            edges, _ = pcg.hashi_edges(isl)
            if len(edges) > 11:
                continue
            sols, done = pcg.hashi_count(isl, need, cap=500)
            self.assertTrue(done)
            self.assertEqual(len(sols), self.brute(isl, need), (isl, need))
        # a plus shape: the crossing pair may not both carry bridges
        isl = [(1, 0), (0, 1), (2, 1), (1, 2)]
        self.assertEqual(len(pcg.hashi_edges(isl)[1]), 1)

    def test_generator_unique_and_deterministic(self):
        for kw in ({}, {"w": 13, "h": 13, "n": 30}):
            for seed in (1, 2, 3):
                p1 = pcg.hashi(seed, **kw)
                self.assertIsNotNone(p1)
                self.assertEqual(p1, pcg.hashi(seed, **kw))
                self.assertEqual(pcg.hashi_stats(p1)["rule_breaks"], [])
                self.assertIn(p1["grade"], ("easy", "medium", "hard"))

    def test_golden(self):
        golden = hashlib.sha256(json.dumps(pcg.hashi(7), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "c1a26ed26345916e")

    def test_checker_catches_bad_sum_and_range(self):
        p = pcg.hashi(1)
        bad = json.loads(json.dumps(p))
        bad["islands"][0][2] += 1
        self.assertTrue(pcg.hashi_stats(bad)["rule_breaks"])
        r = pcg.hashi_range(6, 9, 9, 14, 30)
        self.assertEqual((r["made"], r["rule_breaks"], r["distinct"]), (6, 0, 6))

    def test_cli_solve(self):
        import tempfile, subprocess
        p = pcg.hashi(4)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(pcg.hashi_text(p, blank=True))
        r = subprocess.run([sys.executable, pcg.__file__, "hashi", "--solve", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["bridges"], p["bridges"])


class TestSlitherlink(unittest.TestCase):
    @staticmethod
    def brute(w, h, clues):
        """All single simple loops on a w x h grid: every edge subset with vertex degrees 0/2, one component."""
        n, cell, vert, ends = pcg.slither_geom(w, h)
        count = 0
        for m in range(1, 1 << n):
            on = [m >> e & 1 for e in range(n)]
            if any(sum(on[e] for e in cell[c]) != k for c, k in clues.items()):
                continue
            if pcg.slither_propagate((n, cell, vert, ends), {}, on) is not None:
                count += 1
        return count

    def test_count_equals_brute_force(self):
        self.assertEqual(self.brute(2, 2, {}), 13)  # 4 singles, 4 dominoes, 4 L-trominoes, the full square
        rng = pcg.Rng(11, "t")
        for w, h in ((2, 2), (3, 2)):
            for _ in range(8):
                inside = pcg.slither_region(rng, w, h, 0.5)
                full = pcg.slither_clues_of(pcg.slither_loop_edges(inside, w, h), w, h)
                clues = {c: k for c, k in full.items() if rng.below(2)}
                want = self.brute(w, h, clues)
                sols, done = pcg.slither_count(w, h, clues, cap=100)
                self.assertTrue(done)
                self.assertEqual(len(sols), want, (w, h, clues))

    def test_generator_unique_and_deterministic(self):
        for kw in ({}, {"w": 5, "h": 6, "fill": 0.35}):
            for seed in (1, 2, 3):
                p1 = pcg.slitherlink(seed, **kw)
                self.assertIsNotNone(p1)
                self.assertEqual(p1, pcg.slitherlink(seed, **kw))
                self.assertEqual(pcg.slitherlink_stats(p1)["rule_breaks"], [])
                self.assertIn(p1["grade"], ("easy", "medium", "hard"))
                self.assertLess(p1["givens"], p1["width"] * p1["height"])

    def test_checker_catches_bad_clue_and_two_loops(self):
        p = pcg.slitherlink(1, 5, 5)
        rows = [list(r) for r in p["clues"]]
        y, x = next((y, x) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch != ".")
        rows[y][x] = str((int(rows[y][x]) + 1) % 4)
        bad = dict(p, clues=["".join(r) for r in rows])
        self.assertTrue(pcg.slitherlink_stats(bad)["rule_breaks"])
        two = pcg.slither_loop_edges({(0, 0), (2, 2)}, 3, 3)
        self.assertIsNone(pcg.slither_propagate(pcg.slither_geom(3, 3), {}, two))

    def test_cli_solve(self):
        import tempfile, subprocess
        p = pcg.slitherlink(4, 5, 5)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(chr(10).join(p["clues"]))
        r = subprocess.run([sys.executable, pcg.__file__, "slitherlink", "--solve", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["loop"], p["loop"])


class TestKakuro(unittest.TestCase):
    def test_combos(self):
        self.assertEqual(pcg.kaku_combos(2, 3), [0b110])
        self.assertEqual(len(pcg.kaku_combos(9, 45)), 1)
        self.assertEqual(pcg.kaku_combos(2, 18), [])

    def test_count_equals_brute_force(self):
        import itertools
        g = [list("###"), list("#.."), list("#..")]
        cells = [(1, 1), (2, 1), (1, 2), (2, 2)]
        rng = pcg.Rng(7, "t")
        for _ in range(15):
            val = pcg.kaku_fill(rng, g, pcg.kaku_runs(g))
            clues = pcg.kaku_clues_of(g, val)
            brute = 0
            for ds in itertools.product(range(1, 10), repeat=4):
                v = dict(zip(cells, ds))
                if any(len({v[c] for c in cs}) != len(cs) for _, _, cs in pcg.kaku_runs(g)):
                    continue
                if pcg.kaku_clues_of(g, v) == clues:
                    brute += 1
            n, _, done = pcg.kaku_count(g, clues, cap=999)
            self.assertTrue(done)
            self.assertEqual(n, brute)

    def test_generator_unique_and_deterministic(self):
        for seed in (1, 2, 3):
            for kw in ({}, {"w": 7, "h": 7}, {"sym": True}):
                p1 = pcg.kakuro(seed, **kw)
                self.assertIsNotNone(p1, (seed, kw))
                self.assertEqual(p1, pcg.kakuro(seed, **kw))
                st = pcg.kakuro_stats(p1)
                self.assertEqual(st["rule_breaks"], [], (seed, kw))
                self.assertEqual(st["solutions"], 1)
        p = pcg.kakuro(1)
        bad = dict(p, clues=[dict(p["clues"][0], sum=p["clues"][0]["sum"] + 1)] + p["clues"][1:])
        self.assertTrue(pcg.kakuro_stats(bad)["rule_breaks"])


class TestKakuroSize(unittest.TestCase):
    def test_min_white_floor(self):
        # before 0.103.0 9x9 puzzles had white p50 13 of 64 interior cells: small layouts won by settling first
        for seed in (1, 2, 3, 4):
            p = pcg.kakuro(seed)
            self.assertGreaterEqual(p["white"], 0.35 * 64, seed)
            self.assertEqual(pcg.kakuro_stats(p)["rule_breaks"], [])
        p = pcg.kakuro(5, 11, 11)
        self.assertGreaterEqual(p["white"], 0.35 * 100)
        self.assertIsNotNone(pcg.kakuro(1, min_white=0))


class TestCocktail(unittest.TestCase):
    def test_deterministic_balanced(self):
        self.assertEqual(pcg.cocktail(5), pcg.cocktail(5))
        self.assertNotEqual(pcg.cocktail(5), pcg.cocktail(6))
        for fam in sorted(pcg.CK_FAMILIES):
            for sd in range(1, 11):
                r = pcg.cocktail(sd, family=fam)
                self.assertIsNotNone(r, (fam, sd))
                self.assertEqual(pcg.cocktail_stats(r)["rule_breaks"], [], (fam, sd))
                self.assertTrue(r["name"])

    def test_classics_pass(self):
        ing = lambda *p: [{"name": n, "oz": o} for n, o in p]
        for fam, spec in (("sour", ing(("white rum", 2), ("lime juice", 0.75), ("simple syrup", 0.75))),
                          ("stirred", ing(("rye whiskey", 2), ("sweet vermouth", 1), ("angostura bitters", 2 / 32.0))),
                          ("bitter stirred", ing(("gin", 1), ("campari", 1), ("sweet vermouth", 1)))):
            self.assertEqual(pcg.cocktail_stats({"family": fam, "ingredients": spec})["rule_breaks"], [], fam)

    def test_checker_catches_breaks(self):
        ing = lambda *p: [{"name": n, "oz": o} for n, o in p]
        br = " | ".join(pcg.cocktail_stats({"family": "stirred", "ingredients": ing(
            ("gin", 2), ("lemon juice", 1), ("heavy cream", 1), ("dry vermouth", 1))})["rule_breaks"])
        for want in ("citrus juice in a stirred", "cream with acid", "flavour clash", "acid"):
            self.assertIn(want, br)
        self.assertIn("missing base", " | ".join(pcg.cocktail_stats({"family": "sour", "ingredients": ing(
            ("lime juice", 1), ("simple syrup", 1))})["rule_breaks"]))

    def test_bad_args(self):
        with self.assertRaises(ValueError):
            pcg.cocktail(1, family="punch")


class TestQualityPass(unittest.TestCase):
    """0.102.0 gallery quality pass: sheet markers and the tubes WFC tileset."""

    def test_sheet_colours_markers(self):
        import tempfile
        d = tempfile.mkdtemp()
        g = pcg.GENERATORS["lockkey"](1, 60, 40)
        plain = ["".join(c if c in "#." else "." for c in r) for r in g]
        a, b = os.path.join(d, "a.png"), os.path.join(d, "b.png")
        pcg.grid_png(a, [g], 1)
        pcg.grid_png(b, [plain], 1)
        self.assertNotEqual(open(a, "rb").read(), open(b, "rb").read())
        self.assertEqual(pcg._marker_rgb("a"), bytes([0xe8, 0xb0, 0x20]))
        self.assertEqual(pcg._marker_rgb("A"), bytes([0xd0, 0x30, 0x30]))
        self.assertIsNone(pcg._marker_rgb("~"))

    def test_tubes_tileset_solves_with_variety(self):
        ts = json.load(open(os.path.join(SK, "examples", "tubes.json"), encoding="utf-8"))
        g, _ = pcg.wfc(1, ts, 16, 10)
        kinds = {t for r in g for t in r}
        self.assertGreaterEqual(len(kinds), 10)
        for y in range(10):
            for x in range(15):
                self.assertEqual("E" in g[y][x], "W" in g[y][x + 1])
        self.assertEqual(g, pcg.wfc(1, ts, 16, 10)[0])


if __name__ == "__main__":
    unittest.main()


class TestCards(unittest.TestCase):
    def test_cards_on_budget_deterministic(self):
        self.assertEqual(pcg.card(4), pcg.card(4))
        for sd in range(1, 60):
            cd = pcg.card(sd)
            self.assertIsNotNone(cd, sd)
            self.assertEqual(pcg.card_stats(cd)["rule_breaks"], [], sd)

    def test_vanilla_curve_and_checker(self):
        ok = {"cost": 3, "type": "minion", "rarity": "common", "attack": 3, "health": 4}
        self.assertEqual(pcg.card_stats(ok)["rule_breaks"], [])
        over = dict(ok, attack=6, health=6)
        self.assertIn("over-statted", " ".join(pcg.card_stats(over)["rule_breaks"]))
        bad = {"cost": 2, "type": "spell", "rarity": "common", "effects": [{"kind": "draw", "n": 9}]}
        self.assertIn("out of", " ".join(pcg.card_stats(bad)["rule_breaks"]))
        self.assertEqual(pcg.card_stats({"cost": 2, "type": "spell", "effects": [{"kind": "damage", "n": 5}]})["rule_breaks"], [])

    def test_deck_follows_curve_and_copy_limits(self):
        pool = pcg.card_pool(3, 120)
        self.assertEqual(pool, pcg.card_pool(3, 120))
        for arch in sorted(pcg.CD_CURVES):
            d = pcg.deck_build(3, pool, arch)
            st = pcg.deck_stats(d, sims=300, seed=3)
            self.assertEqual(st["rule_breaks"], [], arch)
            self.assertEqual(st["cards"], 30)
            self.assertLess(st["curve_error"], 0.15, arch)
        aggro = pcg.deck_stats(pcg.deck_build(3, pool, "aggro"), sims=300)
        control = pcg.deck_stats(pcg.deck_build(3, pool, "control"), sims=300)
        self.assertLess(aggro["mean_cost"], control["mean_cost"])
        d = pcg.deck_build(3, pool, "midrange")
        d["cards"] = d["cards"][:29] + [d["cards"][0]] * 2
        self.assertTrue(any("copies" in b or "wants" in b for b in pcg.deck_stats(d, sims=10)["rule_breaks"]))


class TestShip(unittest.TestCase):
    def test_ship_deterministic_sealed_connected(self):
        self.assertEqual(pcg.ship(4), pcg.ship(4))
        for kind in sorted(pcg.SH_KINDS):
            for sd in range(1, 15):
                sh = pcg.ship(sd, kind)
                st = pcg.ship_stats(sh)
                self.assertEqual(st["rule_breaks"], [], (kind, sd))
                self.assertEqual(st["reachable"], 1.0)
                types = [r["type"] for r in sh["rooms"]]
                self.assertIn("bridge", types)
                self.assertIn("engine", types)
                for req in set(pcg.SH_KINDS[kind][5]):
                    self.assertIn(req, types, (kind, sd))

    def test_checker_catches_breaks(self):
        sh = pcg.ship(3)
        g = [list(r) for r in sh["grid"]]
        door = next(r["door"] for r in sh["rooms"] if r["side"] == "starboard" and r["door"])
        g[door[1]][door[0]] = pcg.SH_WALL  # seal a room
        bad = dict(sh, grid=["".join(r) for r in g])
        self.assertTrue(any("no door" in b for b in pcg.ship_stats(bad)["rule_breaks"]))
        g = [list(r) for r in sh["grid"]]
        g[0] = [pcg.SH_WALL] * len(g[0])  # asymmetric hull
        self.assertTrue(any("symmetric" in b for b in pcg.ship_stats(dict(sh, grid=["".join(r) for r in g]))["rule_breaks"]))

    def test_wreck_keeps_bridge_reachable(self):
        self.assertEqual(pcg.ship_wreck(pcg.ship(9)), pcg.ship_wreck(pcg.ship(9)))
        r = pcg.ship_range(60, wreck=True)
        self.assertEqual(r["rule_breaks"], 0)
        self.assertLess(r["reachable_p50"], 1.0)
        self.assertGreater(r["reachable_min"], 0.2)
        self.assertEqual(r["distinct"], 60)


class TestMinesweeper(unittest.TestCase):
    def test_solver_sound_on_random_boards(self):
        # every rule is sound: on random layouts the solver may get stuck but never opens a mine (it asserts)
        rng, stuck = pcg.Rng(5, "t"), 0
        for _ in range(60):
            cells = list(range(1, 64))
            ms = [cells.pop(rng.below(len(cells))) for _ in range(12)]
            r = pcg.mine_solve(8, 8, ms, 0)
            self.assertTrue(r["opened"].isdisjoint(ms))
            self.assertTrue(r["flags"] <= set(ms))
            stuck += not r["cleared"]
        self.assertGreater(stuck, 0)

    def test_fifty_fifty_is_stuck(self):
        # 2x4 strip, one mine in the far corner pair: the numbers cannot tell the two cells apart
        r = pcg.mine_solve(4, 2, [3], 0)
        self.assertFalse(r["cleared"])
        self.assertEqual(r["frontier"], [3, 7])

    def test_3bv(self):
        self.assertEqual(pcg.mine_3bv(3, 3, [4]), 8)
        self.assertEqual(pcg.mine_3bv(4, 1, [3]), 1)

    def test_generator_no_guess_and_deterministic(self):
        for kw in ({}, {"w": 9, "h": 9, "mines": 10}, {"w": 30, "h": 16, "mines": 99}, {"click": (0, 0)}):
            for seed in (1, 2):
                b = pcg.minesweeper(seed, **kw)
                self.assertIsNotNone(b)
                self.assertEqual(b, pcg.minesweeper(seed, **kw))
                self.assertEqual(pcg.mine_stats(b)["rule_breaks"], [])

    def test_golden_and_range(self):
        golden = hashlib.sha256(json.dumps(pcg.minesweeper(7), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, "5675948f6bb7202b")
        r = pcg.mine_range(8, 16, 16, 40, 40)
        self.assertEqual((r["made"], r["rule_breaks"], r["distinct"]), (8, 0, 8))
        bad = pcg.minesweeper(1)
        bad["mines"] = bad["mines"][1:] + [bad["click"][1] * 16 + bad["click"][0]]
        self.assertIn("mine in click zone", pcg.mine_stats(bad)["rule_breaks"])

    def test_cli_solve(self):
        import tempfile
        b = pcg.minesweeper(4)
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(pcg.mine_text(b, numbers=False))
        r = subprocess.run([sys.executable, pcg.__file__, "minesweeper", "--solve", f.name], capture_output=True, text=True)
        os.unlink(f.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)["no_guess"])


class TestPolymaze(unittest.TestCase):
    def test_grids(self):
        cells, nb = pcg.polymaze_grid("polar", 4, 0)
        self.assertEqual([sum(1 for c in cells if c[0] == i) for i in range(4)], [1, 6, 12, 24])
        self.assertEqual(len(nb[0]), 6)
        for shape in ("hex", "square", "polar"):
            cells, nb = pcg.polymaze_grid(shape, 6, 5)
            for c, ns in enumerate(nb):
                for m in ns:
                    self.assertIn(c, nb[m])
        _, nb = pcg.polymaze_grid("hex", 6, 5)
        self.assertEqual(max(len(n) for n in nb), 6)

    def test_perfect_and_deterministic(self):
        for shape in ("hex", "polar", "square"):
            for algo in ("backtrack", "prim", "wilson"):
                for seed in (1, 2, 3):
                    m = pcg.polymaze(seed, shape, 7, 6, algo)
                    self.assertEqual(m, pcg.polymaze(seed, shape, 7, 6, algo))
                    c = pcg.polymaze_check(m)
                    self.assertTrue(c["legal"] and c["perfect"] and c["solvable"], (shape, algo, seed))
                    p = pcg.polymaze_path(m)
                    self.assertEqual((p[0], p[-1]), (m["start"], m["end"]))

    def test_braid_loops_and_broken_maze(self):
        c = pcg.polymaze_check(pcg.polymaze(1, "hex", 10, 8, braid=1.0))
        self.assertTrue(c["connected"] and c["loops"] > 0 and not c["perfect"])
        m = pcg.polymaze(1, "square", 5, 5)
        cut = m["links"][0][0]
        m["links"][0].remove(cut)
        m["links"][cut].remove(0)
        self.assertFalse(pcg.polymaze_check(m)["connected"])
        m = pcg.polymaze(1, "square", 5, 5)
        m["links"][0].append(24)
        self.assertFalse(pcg.polymaze_check(m)["legal"])

    def test_golden_svg_and_cli(self):
        h = lambda m: hashlib.sha256(json.dumps(m, sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(h(pcg.polymaze(7, "polar", 8)), "e154068e7758af42")
        self.assertEqual(h(pcg.polymaze(7, "hex", 9, 7, "wilson")), "a700346f0e4e2116")
        self.assertTrue(pcg.polymaze_svg(pcg.polymaze(2, "polar", 5), path=True).startswith("<svg"))
        r = subprocess.run([sys.executable, pcg.__file__, "polymaze", "--shape", "polar", "--range", "5"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["rule_breaks"], 0)


class TestAudioRender(unittest.TestCase):
    def test_sfx_presets(self):
        import tempfile
        for pre in pcg.SFX_PRESETS:
            a = pcg.sfx(3, pre)
            self.assertEqual(a, pcg.sfx(3, pre))
            st = a["stats"]
            self.assertGreater(st["seconds"], 0.02)
            self.assertEqual(st["noise_share"], 1.0 if pre in ("explosion", "hit") else 0.0)
            if pre in ("laser", "explosion", "hit"):
                self.assertLess(st["sweep_oct"], 0)
            if pre == "hurt":
                self.assertLess(st["sweep_oct"], 0)
            if pre in ("jump", "coin", "powerup", "select", "teleport"):
                self.assertGreater(st["sweep_oct"], 0)
            rg = pcg.sfx_range(20, pre)
            self.assertEqual(rg["distinct"], 20)
            lo, hi = pcg.SFX_PRESETS[pre]["dur"]
            self.assertTrue(lo - 1e-6 <= rg["seconds"]["min"] and rg["seconds"]["max"] <= hi + 1e-6)
        wide = pcg.sfx_range(40, "laser", 1.0)["seconds"]
        self.assertGreater(wide["max"] - wide["min"], pcg.sfx_range(40, "laser")["seconds"]["max"] - pcg.sfx_range(40, "laser")["seconds"]["min"])
        with self.assertRaises(ValueError):
            pcg.sfx(1, "kazoo")
        d = tempfile.mkdtemp()
        a, b = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
        pcg.render_sfx_wav(pcg.sfx(5, "explosion"), a)
        info = pcg.render_sfx_wav(pcg.sfx(5, "explosion"), b)
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())
        self.assertAlmostEqual(info["seconds"], pcg.sfx(5, "explosion")["params"]["dur"], places=2)

    def test_melody_over_chords(self):
        import tempfile
        for minor in (False, True):
            for cad in ("authentic", "deceptive", "half"):
                for sd in range(1, 16):
                    pr = pcg.chords(sd, key="D", minor=minor, cadence=cad)
                    m = pcg.melody(sd, pr)
                    st = pcg.melody_stats(m, pr)
                    self.assertEqual((st["strong_off_chord"], st["out_of_scale"]), (0, 0))
                    self.assertTrue(st["ends_on_root"])
                    self.assertLessEqual(st["max_leap"], 7)
                    self.assertEqual(m["notes"][-1]["dur"], 16)
                    self.assertEqual(sum(n["dur"] for n in m["notes"]), 16 * len(pr["chords"]))
        pr = pcg.chords(4)
        self.assertEqual(pcg.melody(4, pr), pcg.melody(4, pcg.chords(4)))
        self.assertEqual(len({tuple(n["midi"] for n in pcg.melody(sd, pr)["notes"]) for sd in range(1, 21)}), 20)
        golden = hashlib.sha256(json.dumps(pcg.melody(7, pcg.chords(7)), sort_keys=True).encode()).hexdigest()[:16]
        self.assertEqual(golden, GOLDEN_MELODY)
        with self.assertRaises(ValueError):
            pcg.melody(1, pr, low=60, high=65)
        d = tempfile.mkdtemp()
        a, b = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
        info = pcg.render_song_wav(pr, pcg.melody(4, pr), a, bpm=120)
        pcg.render_song_wav(pcg.chords(4), pcg.melody(4, pcg.chords(4)), b, bpm=120)
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())
        self.assertAlmostEqual(info["seconds"], 8 * 2.0 + 0.6, places=2)

    def test_wav_render_rhythm_and_chords(self):
        import tempfile, wave
        d = tempfile.mkdtemp()
        r = pcg.rhythm(1)
        a = os.path.join(d, "a.wav")
        b = os.path.join(d, "b.wav")
        info = pcg.render_rhythm_wav(r, a)
        pcg.render_rhythm_wav(pcg.rhythm(1), b)
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())
        with wave.open(a) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, pcg.WAV_RATE))
            frames = w.readframes(w.getnframes())
        vals = [abs(v) for v in __import__("struct").unpack("<%dh" % (len(frames) // 2), frames)]
        self.assertTrue(29000 <= max(vals) <= 29300)  # -1 dBFS peak
        self.assertGreater(sum(vals) / len(vals), 500)  # not silent
        self.assertAlmostEqual(info["seconds"], 32 * (4 * 60 / 110 / 16) + 0.3, places=2)
        c = os.path.join(d, "c.wav")
        ci = pcg.render_chords_wav(pcg.chords(1), c, bpm=120)
        self.assertAlmostEqual(ci["seconds"], 9 * 1.0 + 0.2, places=2)
        out = json.loads(subprocess.run([sys.executable, os.path.join(os.path.dirname(pcg.__file__), "pcg.py"),
                                         "chords", "--seed", "2", "--wav", c], capture_output=True, text=True,
                                        check=True).stdout)
        self.assertEqual(out["audio"]["wav"], c)
        self.assertNotIn("audio", pcg.chords(2))


class TestMidiExport(unittest.TestCase):
    """--mid: SMF type 1 round-trips through read_midi with the same notes, timing and tempo."""

    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()

    def test_rhythm_round_trip(self):
        r = pcg.rhythm(7, bars=2)
        p = os.path.join(self.d, "r.mid")
        info = pcg.write_midi(p, pcg.midi_parts_rhythm(r), bpm=110)
        m = pcg.read_midi(p)
        self.assertEqual((m["format"], m["ppq"], m["tempo_us"]), (1, 480, round(60000000 / 110)))
        tps = 480 * 4 // r["steps"]
        mel = [t for t in m["tracks"] if t["name"] == "melody"][0]["notes"]
        self.assertEqual([(s, d, k) for s, d, k, _, _ in mel],
                         [(n["step"] * tps, n["dur"] * tps, n["midi"]) for n in r["notes"]])
        kick = [t for t in m["tracks"] if t["name"] == "kick"][0]["notes"]
        self.assertEqual(len(kick), r["patterns"]["kick"].count("x"))
        self.assertTrue(all(ch == 9 and k == 36 for _, _, k, _, ch in kick))
        self.assertEqual(info["notes"], sum(len(t["notes"]) for t in m["tracks"]))

    def test_chords_and_song(self):
        c = pcg.chords(3)
        p = os.path.join(self.d, "c.mid")
        pcg.write_midi(p, pcg.midi_parts_chords(c), bpm=80)
        m = pcg.read_midi(p)
        self.assertEqual([t["name"] for t in m["tracks"][1:]], ["soprano", "alto", "tenor", "bass"])
        self.assertEqual([k for _, _, k, _, _ in m["tracks"][1]["notes"]], [ch["satb"][0] for ch in c["chords"]])
        mel = pcg.melody(3, c)
        p2 = os.path.join(self.d, "s.mid")
        pcg.write_midi(p2, pcg.midi_parts_melody(mel, c), bpm=100)
        names = [t["name"] for t in pcg.read_midi(p2)["tracks"]]
        self.assertEqual(names[1:3] + names[-1:], ["chords", "bass", "melody"])

    def test_cli_deterministic_bytes(self):
        sc = os.path.join(os.path.dirname(pcg.__file__), "pcg.py")
        outs = []
        for i in range(2):
            p = os.path.join(self.d, "m%d.mid" % i)
            res = json.loads(subprocess.run([sys.executable, sc, "melody", "--seed", "4", "--song", os.path.join(self.d, "s.wav"),
                                             "--mid", p], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(res["midi"]["path"], p)
            outs.append(open(p, "rb").read())
        self.assertEqual(outs[0], outs[1])
        self.assertTrue(outs[0].startswith(b"MThd"))
        self.assertNotIn("midi", pcg.melody(4, pcg.chords(4)))

    def test_bad_key_raises(self):
        with self.assertRaises(ValueError):
            pcg.write_midi(os.path.join(self.d, "x.mid"), [{"name": "x", "channel": 0, "notes": [(0, 10, 130, 90)]}])
