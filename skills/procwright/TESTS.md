# Tests: procwright

Related: [RESEARCH.md](RESEARCH.md), [CHANGELOG.md](CHANGELOG.md), [LEARNINGS.md](LEARNINGS.md).

Test runs for [SKILL.md](SKILL.md). Cases live in `evals/evals.json`. A test passes on evidence (a tool call, a file), never on the transcript's claim. Entry shape: `### T-YYYYMMDD-n · date · harness · env · passed/total`. Newest first.

## Runs

### T-20261219-3 · 2026-12-19 · claude plugin eval --ablation none · Windows 11 · trigger-9 3/3
- trigger-9 (seeded heightmap rivers flowing downhill, slope-avoiding village roads with bridges, connected over many seeds): 3/3 fired (runs hit the 3-turn cap after the Skill call, as designed).
- evals/trigger-8 had never been made as a case folder (only in evals.json); added with trigger-9. The CLI reads evals/<case>/, not skills/procwright/evals/evals.json.
- led to: none

### T-20261219-2 · 2026-12-19 · claude plugin eval --ablation none · Windows 11 · trigger-7 3/3
- trigger-7 (tree dungeons, want a loop, locked door with key on the loop, one-way drop back, prove beatable): 3/3 fired; baseline without the skill 0/3.
- Default ablation runs only the [without] baseline lines last; pass `--ablation none` or read the full output, not `tail`.
- led to: none

### T-20261219-1 · 2026-12-19 · claude plugin eval (--ablation none) · Windows 11 · 5/5 new cases after one tune
- New cases for the newer pcg.py commands and the other two "Not for" siblings: trigger-4 (streaky loot, pity, shuffle bag), trigger-5 (seeded maze plus Dijkstra flee map), trigger-6 (hydraulic erosion of fBm), decoy-2 (Mandelbrot poster, fractalwright), decoy-3 (procedural vs handcrafted levels, ludowright).
- trigger-5, trigger-6, decoy-2, decoy-3: 3/3 each.
- trigger-4: 0/3 at first (description never named loot); added "loot tables (shuffle bag, pity)" and 'streaky loot drops' to the description; rerun 3/3.
- Existing cases still match the description (decoy-1 maps, triggers on caves, seeds, WFC). One `--case` flag per run: the CLI keeps only the last, and a `[456]` glob matched nothing.
- led to: none

### T-20261218-1 · 2026-12-18 · claude plugin eval (--ablation none) · Windows 11 · 5/5 run, action-1 not runnable here
- trigger-1, trigger-2, trigger-3: 3/3 each (trigger-1 hit the 3-turn cap after firing; the Skill call is the evidence).
- outcome-1: 1/1 (judge: hash() salting and chunk-order points both made).
- decoy-1: 2/3 at first (fired on a D&D world map); description's "Not for" clause sharpened to name world, region and campaign maps with cities and rivers; rerun 3/3.
- action-1: not run. A Bash grant on Windows makes every run refuse to start (no sandbox backend), so action cases need Linux or macOS.
- Cases live as `evals/<id>/` (prompt.md, case.yaml, graders/) generated from `skills/procwright/evals/evals.json`.

Unit tests for pcg.py: `python -m unittest discover -s tests` (23 pass, 2026-12-18, 0.2.0).

- T-20261219-herringbone · trigger-10 (herringbone Wang tiles) 3/3 with skill, 0/3 baseline, delta +1.00, $2.44 (claude plugin eval, Windows).
- T-20261219-rhythm · trigger-13 (seeded music: Euclidean drums + scale-locked melody) 3/3 with skill; baseline arm not awaited (eval timeout ~900 s). claude plugin eval, Windows.
- T-20261219-floorplan · trigger-12 (house floorplan by recursive subdivision) 3/3 with skill; baseline arm cut by the 900 s timeout (1 run, 0/1, timed out). claude plugin eval, Windows.
- T-20261219-affix · trigger-11 (Diablo-style item/affix generator) 3/3 with skill (each hit the 3-turn cap after invoking it), baseline 0/2 scored before the 590 s outer timeout cut run 3, about $1.8 (claude plugin eval, Windows).
- T-20261219-streets · trigger-17 (planar city street network with blocks and connectivity checks) 3/3 with skill, 0/3 without (delta +1.00), $1.07 for 6 runs, one baseline run hit the 300 s cap. claude plugin eval, Windows.
- T-20261219-lots · trigger-25 (street lots with a floorplan each, building-in-lot and door-on-street checks) 3/3 with skill, 0/3 without (delta +1.00), $0.95 for 6 runs, 255 s. Same run after the description trim to 1016 chars: trigger-7 (loot/lock prompt) 3/3 with, 0/3 without (delta +1.00, one baseline run hit the 420 s cap), $2.09, 828 s. claude plugin eval, Windows.
- T-20261219-texsynth · trigger-24 (grow a texture from an ASCII/PPM exemplar with window-match and seam checks) 3/3 with skill, 0/3 without (delta +1.00), $1.20 for 6 runs, 239 s. claude plugin eval, Windows.
- T-20261219-conlang · trigger-23 (per-culture conlangs with phonotactic and distinctness checks) 3/3 with skill, 0/3 without (delta +1.00, one baseline run hit the 300 s cap), $1.46 for 6 runs, 597 s. claude plugin eval, Windows.
- T-20261219-history · trigger-22 (seeded faction history chronicle with a no-dead-faction check over seeds) 3/3 with skill, 0/3 without (delta +1.00; runs hit the 300 s cap after invoking), $2.24 for 6 runs, 1621 s. claude plugin eval, Windows.
- T-20261219-sokoban · trigger-21 (solvable Sokoban generator with min-push difficulty over seeds) 3/3 with skill, 0/3 without (delta +1.00, one baseline run hit the 300 s cap), $2.24 for 6 runs, 930 s. claude plugin eval, Windows.
- T-20261219-prefab · trigger-20 (dungeon prefab stitching with door sockets, overlap rejection and connectivity over seeds) 3/3 with skill, 0/3 without (delta +1.00, two baseline runs hit the 300 s cap), $1.84 for 6 runs. claude plugin eval, Windows.
- T-20261219-life · trigger-19 (rule-string Life-like and Generations CA with period detection) 3/3 with skill, 0/3 without (delta +1.00), $0.78 for 6 runs. claude plugin eval, Windows.
- T-20261219-autotile · trigger-18 (blob-47 autotiling of a cave grid with tile coverage over seeds) 3/3 with skill, 0/3 without (delta +1.00), $1.64 for 6 runs. claude plugin eval, Windows.
- T-20261219-creature · trigger-16 (creature part assembly with sockets, symmetry and budget) 3/3 with skill (run 2 hit the 300 s cap after invoking it), $0.14-0.39 a run; baseline arm not awaited. claude plugin eval, Windows.
- T-20261219-galaxy · trigger-15 (spiral-arm galaxy with per-star planetary systems) 3/3 with skill, about $0.20 a run; baseline arm not awaited. claude plugin eval, Windows.
- T-20261219-quest · trigger-14 (Doran-Parberry quest grammar with completability checks): with-skill runs 2 and 3 scored 1.00 (Skill called; runs hit the 300 s per-run cap after invoking it), run 1's line was cut from the captured tail; baseline arm cut by the 900 s timeout. claude plugin eval, Windows.
- T-20261219-ecosim · trigger-26 (rabbits/grass/foxes ecosystem with ledger, coexistence and cycle checks) 3/3 with skill ($0.20-0.22), 0/3 without (baseline run 1 timed out at 300 s), delta +1.00. claude plugin eval, Windows.
- T-20261219-dialogue · trigger-27 (seeded NPC conversation graph with reachability, termination and flag checks) 3/3 with skill ($0.12-0.25), 0/3 without (all three baseline runs timed out at 300 s), delta +1.00. claude plugin eval, Windows.
- T-20261219-ltl · trigger-28 ('random names' for villages and NPCs, seeded; the phrase trimmed from the description earlier, untested until now) 3/3 with skill, 0/3 without, delta +1.00, $1.58 for 6 runs. claude plugin eval, Windows. Unit test test_life_ltl_hex_and_rle added (99 tests).
- T-20261219-wang16 · trigger-29 (water/grass/rock transition tiles proven to line up) 3/3 with skill, 0/3 without, delta +1.00, $0.85 for 6 runs. claude plugin eval, Windows. Unit tests test_wang_edge, test_wang_corner_terrains, test_wang_cli (102 tests).
- T-20261219-verse · trigger-30 (generated couplets/limericks that scan, with automatic meter and rhyme checks) 3/3 with skill, 0/3 without, delta +1.00, $1.13 for 6 runs, 1086 s (one with-run and one baseline run hit the 300 s cap after the skill decision). claude plugin eval, Windows. Unit test test_verse_meter_rhyme_and_checker (103 tests).
- T-20261219-saga · trigger-31 (one seed: history, conlang names, quests from unresolved conflicts, checked) 3/3 with skill, 0/3 without, delta +1.00, $0.75 for 6 runs, 213 s. claude plugin eval, Windows. Unit test test_saga_names_and_hooks (104 tests).
- T-20261219-sagadlg · trigger-32 (quest giver offers each quest in a branching conversation, checked acceptable and never stuck) 3/3 with skill, 0/3 without, delta +1.00, $1.07 for 6 runs, 316 s. claude plugin eval, Windows. Unit test test_saga_giver_dialogue (105 tests).
- T-20261219-forest · trigger-33 (survival-game forest: light competition, pioneers then shade-tolerant succession, storms, seeded, ledger check) 3/3 with skill, 0/3 without, delta +1.00, $1.85 for 6 runs, 692 s. claude plugin eval, Windows. Unit test test_forest_succession_and_checks (106 tests).
- T-20261219-voxcave · trigger-35 (3D voxel mining caves, reachable on foot, layer-by-layer view) 3/3 with skill, 0/3 without (one baseline run hit the 300 s cap), delta +1.00, $2.76 for 6 runs, 1272 s. claude plugin eval, Windows. Unit tests tests/test_voxcave.py (6).
- T-20261219-tensorstreets · trigger-36 (rotated-grid and ring-road districts blended, planar, check streets follow directions) 3/3 with skill, 0/3 without, delta +1.00, $1.42 for 6 runs, 586 s. claude plugin eval, Windows. Unit test test_streets_tensor_field_aligns_and_stays_planar (119 tests).
- T-20261219-pieces · trigger-40 (falling-block game piece randomizer, 7-bag vs TGM history, drought/flood comparison)
- T-20261219-chords · trigger-39 (seeded roguelike chord progressions with functional harmony, cadences, SATB without parallel fifths) 3/3 with skill, 0/3 without, delta +1.00, $3.39 for 6 runs, 509 s. claude plugin eval, Windows. Unit test test_chords_harmony_and_voice_leading (129 tests).
- T-20261219-kakuro · trigger-38 (seeded kakuro grids for a puzzle game, exactly one valid filling, check uniqueness) 3/3 with skill, 0/3 without, delta +1.00, $1.54 for 6 runs, 548 s. claude plugin eval, Windows. Unit tests TestKakuro (127 tests).
- T-20261219-nonogram · trigger-37 (daily picross from a date seed, exactly one solution, no guessing, prove uniqueness) 3/3 with skill, 0/3 without, delta +1.00, $0.97 for 6 runs, 282 s. claude plugin eval, Windows. Unit tests TestNonogram (124 tests).
- T-20261219-popmaps · trigger-34 (enemies and coins on solvable Sokoban rooms and stitched room-template dungeons, same push count, coins reachable) 3/3 with skill, 0/3 without, delta +1.00, $1.04 for 6 runs, 322 s. claude plugin eval, Windows. Unit tests TestPopulateMaps (109 tests).
- led to: none

## T-20261219-c90 trigger-56 (0.78.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-56 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.35). SKILL.md change: sfx preset list gains select, hurt, teleport.

## T-20261219-c91 trigger-58 (0.79.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-58 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $2.43, 819 s). SKILL.md change: `--mid` MIDI export on rhythm, chords, melody.

## T-20261219-c92 trigger-59 (0.80.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-59 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.41, 641 s). SKILL.md change: `--chip NES` on sfx. Unit tests tests/test_chip.py (6), full suite 217+ OK.

## T-20261219-c93 trigger-60 (0.81.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-60 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.20, 1321 s; some runs hit the 300 s cap after the Skill call, score unaffected). SKILL.md change: `--chip NES|GB`. tests/test_chip.py 12, full suite 223 OK.

## T-20261219-c94 trigger-61 (0.84.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-61 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $2.46, 735 s). SKILL.md change: `--chip NES|GB|SNES`. Full suite 229 OK.

## T-20261219-c95 trigger-61 (0.84.1)
`claude plugin eval . --trust-plugin --case trigger-61 --runs 3` (with-without): with 1.00, without 0.00, +1.00 (6 runs, $1.31, 688 s). Change: tools/wiki_gallery.py --recipes (no SKILL.md behaviour change). Full suite 231 OK incl. RecipeTests.

## T-20261219-c97 trigger-62 (0.85.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-62 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.30, 726 s; one baseline run hit the 300 s cap, score unaffected). SKILL.md change: `--chip NES|GB|SNES|GEN`. tests/test_chip.py 22, full suite 236 OK.

## T-20261220-c110 trigger-72 (0.96.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-72 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.33, 508 s). SKILL.md change: Norinori row (`scripts/norinori.py`). tests/test_norinori.py 5 OK, full suite 290 OK.

## T-20261220-c109 trigger-71 (0.95.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-71 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.40, 532 s; one baseline run hit the 300 s cap, score unaffected). SKILL.md change: agate/geode row (`scripts/agate.py`). tests/test_agate.py 6 OK, full suite 285 OK.

## T-20261220-c108 trigger-70 (0.94.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-70 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $2.03, 379 s). SKILL.md change: ray-gun row (`scripts/raygun.py`). tests/test_raygun.py 6 OK, full suite 279 OK.

## T-20261220-c107 trigger-69 (0.93.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-69 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.40, 538 s; one baseline run hit the 300 s cap, score unaffected). SKILL.md change: circuit-board row (`scripts/pcb.py`). tests/test_pcb.py 6 OK, full suite 273 OK.

## T-20261220-c103 trigger-68 (0.92.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-68 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.12, 901 s; one baseline run hit the 300 s cap, score unaffected). SKILL.md change: `--chip ...|SB|PAULA`. tests/test_chip.py 52 OK, full suite 267 OK.

## T-20261220-c102 trigger-67 (0.91.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-67 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $2.06, 538 s). SKILL.md change: `--chip ...|OPL2|SB`. tests/test_chip.py 47 OK, full suite 262 OK.

## T-20261220-c101 trigger-66 (0.90.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-66 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.78, 495 s). SKILL.md change: `--chip ...|PCSPK|OPL2`. tests/test_chip.py 42 OK, full suite 257 OK.

## T-20261220-c100 trigger-65 (0.89.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-65 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.56, 1042 s; one baseline run hit the 300 s cap, score unaffected). SKILL.md change: `--chip NES|GB|SNES|GEN|SID|APPLE2|PCSPK`. tests/test_chip.py 37 OK, full suite 252 OK.

## T-20261220-c99 trigger-64 (0.88.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-64 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.24, 667 s). SKILL.md change: `--chip NES|GB|SNES|GEN|SID|APPLE2`. tests/test_chip.py 32 OK.

## T-20261220-c98 trigger-63 (0.86.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-63 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.17, 1165 s; two runs hit the 300 s cap, scores unaffected). SKILL.md change: `--chip NES|GB|SNES|GEN|SID`. tests/test_chip.py 27 OK.

## T-20261220-c111 trigger-73 (0.97.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-73 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.14, 468 s). SKILL.md change: LITS row (`scripts/lits.py`). tests/test_lits.py 6 OK; full suite 296 OK.

## T-20261220-c112 trigger-74 (0.98.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-74 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $3.06, 814 s). SKILL.md change: Heyawake row (`scripts/heyawake.py`). tests/test_heyawake.py 5 OK; full suite 301 OK.

## T-20261220-c113 trigger-75 (0.99.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-75 --ablation with-without`: with 1.00, without 0.00, +1.00 (6 runs, $1.58, 924 s; one baseline run timed out at 300 s, scored 0). SKILL.md change: agate `--eyes`, norinori grade, raygun suffix, pcb `sheet` in the rows. Full suite 306 OK.

## T-20261220-c114 trigger-76 (0.100.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-76 --ablation with-without` (shmup pixel-art enemy sprites): with 1.00, without 0.00, +1.00 (6 runs, $0.87, 978 s; all three baseline runs timed out at 300 s and scored 0). SKILL.md change: pixel sprites row (`scripts/sprite.py`). Full suite 310 tests: test_size failed once on a long SKILL.md row (16128 > 16000), fixed by shortening it.

## T-20261220-c115 trigger-77 (0.101.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-77 --ablation with-without` (RPG inventory icons): with 1.00, without 0.00, +1.00 (6 runs, $2.52, 730 s). SKILL.md change: sprite row now also names item icons (`icon.py`). Full suite 314 OK after shortening that row (test_size failed on a separate row).

## T-20261220-c119 trigger-78 (0.104.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-78 --ablation with-without` (furnish BSP rooms by role, prove no path blocked): with 1.00, without 0.00, +1.00 (6 runs, $1.97, 621 s). SKILL.md change: grid row names `dress`. Full suite 325 tests OK.

## T-20261220-c120 trigger-79 (0.106.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-79 --ablation with-without` (seeded seamless rain/wind/thunder/cricket loops with a waveform-position video): with 1.00, without 0.00, +1.00 (6 runs, $2.03, 740 s; one baseline run timed out at 300 s and scored 0). SKILL.md change: audio row names `ambience.py`. Full suite 331 tests OK.

## T-20261231-breed trigger-80 (0.108.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-80 --ablation with-without` (offspring of two finished sprites): with 1.00, without 0.00, +1.00 (6 runs, $0.69).

## T-20261231-critter trigger-81 (0.109.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-81 --ablation with-without` (animated pixel creatures without art): with 1.00, without 0.00, +1.00 (6 runs, $2.23, 1235 s; one baseline run timed out at 300 s and scored 0).

## T-20261231-clockwork trigger-82 (0.110.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-82 --ablation with-without` (clocks with visible gears that show the right time): with 1.00, without 0.00, +1.00 (6 runs, $2.78, 1073 s).

## T-20261231-bricks trigger-83 (0.111.0)
`claude plugin eval . --no-publish --trust-plugin --case trigger-83 --ablation with-without` (a brick model with building steps that holds together): with 1.00, without 0.00, +1.00 (6 runs, $0.90).
