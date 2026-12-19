---
name: procwright
description: "Procedural generation for games and art, with the checks that prove it works: seeded RNG and hashing that replay anywhere, noise (Perlin, value, fBm, ridged, domain warp), Poisson-disc scatter, cellular-automata caves, BSP and drunkard-walk dungeons, wave function collapse, L-systems, Tracery grammars, rhyming metered verse, Markov names, loot tables, NPC dialogue graphs, plus determinism tests, connectivity and solvability checks, expressive range over seeds and contact sheets, all from one standard-library Python CLI. Use on 'procedurally generate', 'procgen', 'make a level/dungeon/cave generator', 'noise terrain', 'wave function collapse', 'L-system tree', 'random names', 'streaky loot drops', 'why does my seed give different output', 'is my generator samey', 'check my generator'. Also 'refresh procwright'. Not for world, region or campaign maps with cities, rivers or kingdoms, or D&D and tabletop maps (mapwright), fractal art (fractalwright), or whether a game should use procgen at all (ludowright)."
license: MIT
metadata:
  version: "0.62.0"
---

# procwright

You build generators that replay from a seed and prove their output is good across many seeds, never by eyeballing five.

`PCG` means `python "<this folder>/scripts/pcg.py"` (`python3` on macOS and Linux). Run it; do not read it. `PCG -h` and `PCG <cmd> -h` list the options. Knowledge is in [kb/INDEX.md](kb/INDEX.md): open only what the job needs.

## Step 0: freshness

Read [evergreen.json](evergreen.json) with the first kb file (parallel reads). If today is on or after `next_due` or `contradiction` is set, say so in one line, do the task, then refresh per [MAINTENANCE.md](MAINTENANCE.md).

## Step 1: pin the job

Ask at most three questions together only if the request leaves them open: what artefact (level, terrain, scatter, plant, building, text, names, loot), what engine or language it ships in, and what "good" means (connected, solvable, varied, on-style). Write the guarantees down before picking a method: necessary content (start to exit, key before lock) needs a hard check; optional content may fail softly.

## Step 2: pick the method

| Artefact | Method | Load |
|---|---|---|
| seeds, replay, chunked or infinite worlds, cross-platform | own PRNG, streams per purpose, coordinate hash | [kb/determinism.md](kb/determinism.md) |
| terrain, textures, clouds | noise, fBm, domain warp, redistribution, erosion | [kb/noise-and-terrain.md](kb/noise-and-terrain.md) |
| whole planets, moons, gas giants (26 archetypes) and photoreal game backgrounds: base on the ground, low orbit, ship's view | sphere noise, plates or stagnant lid, crater SFD, 1/g relief, stream power, physical sky and tone mapping; `scripts/planet.py make`, `ground`, `orbit`, `space`, `profile`, `sheet`, `check` | [kb/planetary-terrain.md](kb/planetary-terrain.md) |
| caves, dungeons, levels, lock and key | CA, BSP, walk, maze, DLA, Delaunay+MST, templates, mission graphs | [kb/levels.md](kb/levels.md) |
| 3D voxel caves (mining games, block worlds) | 3D CA on the 26-neighbourhood or Perlin worms, 6-connected flood fill, `--connect keep/tunnel`, Z-slice contact sheet; `scripts/voxcave.py ca`, `worms`, `range` | [kb/levels.md](kb/levels.md) |
| tiles that must fit, towns from a sample | WFC, model synthesis, MarkovJunior | [kb/wfc-and-constraints.md](kb/wfc-and-constraints.md) |
| scatter, plants, buildings | Poisson-disc, Voronoi/Lloyd, L-systems, space colonisation, shape grammars | [kb/placement-plants-buildings.md](kb/placement-plants-buildings.md) |
| names, descriptions, quests, loot text | Tracery, Markov, tagged tables | [kb/text-and-tables.md](kb/text-and-tables.md) |
| is it good, is it samey, does it replay | the evaluation loop | [kb/evaluation.md](kb/evaluation.md) |

Prototype with `PCG`: grid generators cave, bsp, walk, maze, prim, dla, spacecol, rogue, sieve, ruin, lockkey, cyclic, mission, herringbone, floorplan, prefab (hand-made room templates stitched door to door with overlap rejection, checked connected) (all work with `range` and `sheet`), plus rooms, wfc, noise, erode, roads (rivers plus slope-aware A* roads with bridges), voronoi, poisson, lsys, grammar, markov, loot, cocktail (recipe grammar: family ratio templates (sour, daisy, stirred, old fashioned, highball, spritz, flip, bitter stirred), ingredients by role picked for flavour affinity with clash rules, re-rolled until ABV, sugar and acid after dilution sit in the family band, grammar names; `--check` re-checks a recipe), crossword (crossword fill: 180-degree symmetric blocks keeping every entry 3 to 5 letters, then a backtracking fill from a bundled two-tier word list, most-constrained slot first with forward checking and no repeats; fill score, weak words and block share; `--words` for your own list, `--check grid.txt` re-checks a grid), constellation (star maps: magnitude power law, MST-cut figures closed into loops by relative-neighbourhood edges, Markov names, Greek-letter star labels, myth blurbs, checked for crossings and the fitted magnitude slope), racetrack (closed racing circuits from a perturbed convex hull and a Catmull-Rom spline, re-rolled until the loop never crosses itself, with corner count, left/right split, tightest radius and longest straight), platform (Spelunky-style side-view levels: solution path through a room grid, random chunks, jump-reachability check with repair), pieces (Tetris piece randomizers: random, NES reroll, 7-bag, 14-bag, TGM1/2 history and TGM3 drought pool, with drought, flood and S/Z-run stats; `--compare N` tabulates them over seeds), affix (items with rarity tiers, affix exclusion groups and a value budget), creature (body-plan part assembly: typed sockets filled or capped, mirrored limbs, part budget), rhythm (Euclidean drum patterns plus a scale-locked Markov melody as a note list), chords (functional-harmony progressions: a Markov chain over Roman numerals, T to PD to D to T, ending in an authentic, half, plagal or deceptive cadence, voiced SATB by a Viterbi search that forbids parallel fifths and octaves, crossing, wide spacing and doubled leading tones), quest (Doran-Parberry motivation-to-action quest trees, checked completable), life (Life-like and Generations cellular automata from a rule string such as B3/S23 or Brian's Brain B2/S/C3, hex (`B2/S34H`), von Neumann and Larger than Life range-r rules (`bosco`, `majority`), Golly RLE read/write, with still-life, period and extinction detection), streets (city road network grown Parish-Mueller style with snapping, kept planar, blocks from its faces; `--field grid|radial|mix` steers streets along a tensor field; `--lots` puts a floorplan building on every street lot, checked inside its lot with the door on the street) nonogram (picross puzzles: picture to clues, repaired until line solving alone finds it, so unique with no guessing; `--solve clues.json` counts solutions of your own), kakuro (cross-sum puzzles: layout, digits, run sums, then digit repairs where two fillings differ until a propagate-and-branch search finds exactly one; `--solve puzzle.json` counts your own), slitherlink (loop puzzles: a grown region's boundary loop, every cell's edge count, then clues removed while a propagate-and-branch search still finds exactly one loop; graded easy, medium or hard by search nodes; `--solve clues.txt` counts your own), sokoban (box-pushing puzzles by reverse play from the solved state, each proven solvable by a push-optimal BFS, min pushes as difficulty; `--solve level.xsb` solves your own), conlang (a constructed language per seed: phoneme inventory, syllable structure, phonotactic bans and a spelling, then a lexicon and place and person names that all obey it, checked by an independent parse), history (factions on a region graph over N years: settle, war, conquest, alliance, betrayal, split, fall, as a dated chronicle checked by replay so no fallen faction acts), saga (history + conlang + quest in one seed: every region, faction and ruler named in the seed's language, quest hooks from the chronicle's open threads with targets only from its names; `--dialogue` gives each quest giver a conversation that offers its hooks) dialogue (NPC conversation graphs from a hub and topic grammar with flag conditions, checked by a walk of the node-and-flags state graph: every node reachable, every path ends, no test on a flag nothing sets; `--check my.json` checks your own), forest (individual trees competing for light: fast shade-intolerant pioneers take open ground, shade-tolerant trees replace them, storms open gaps; checked by a per-species ledger and a brute-force light re-count), ecosim (predator/prey/grass agents on a torus, population series checked by a birth-death ledger, coexistence rate and oscillation period over seeds), texsynth (grow a texture from a small text-grid or PPM exemplar by image quilting with a min-error seam cut or Efros-Leung sampling, checked by window match against a shuffled baseline) verse (poems in meter and rhyme: couplet, quatrain, trochaic, limerick, sonnet, haiku from a stress-and-rhyme lexicon, every line re-scanned from the text for meter, rhyme and grammar; `--scheme`/`--meter` for your own forms, `--lexicon` for your own words) and galaxy (spiral-arm stars, each with planets on Titius-Bode-like orbits, frost line and habitable zone); `autotile` turns any grid into blob-47 tile indices and says which of the 47 tiles it needs (`--set 16` Wang edge tiles, `--set corner` dual-grid corner tiles, `--terrain "~,.,^"` multi-terrain transitions checked edge to edge with every neighbour); `populate` places enemies, treasure and checkpoints on any grid (prefab maps too) by depth from S, re-checked reachable from S (`--patrol K` adds looped enemy patrols; `sokoban --populate` adds enemies and treasure that leave the push count unchanged). Pick one and its options from [kb/generators.md](kb/generators.md); then port to the user's language with the same algorithm. Library picks and licences: [kb/libraries.md](kb/libraries.md).

## Step 3: rules that agents get wrong

1. Never the global RNG (`Math.random`, module `random`, `UnityEngine.Random`, `System.Random` seeded). Pass an explicit generator; one stream per subsystem from one master seed.
2. Never `hash()` in Python or `string.GetHashCode` in .NET for seeds: both change per process. Use a stable hash (`PCG seed <parts>`).
3. Infinite or chunked worlds hash (seed, x, y); a sequential stream makes chunks depend on visit order.
4. Decide on integers; keep transcendental maths out of anything that must match across platforms, round floats before storing or hashing.
5. Iterate sets and dicts in sorted order before drawing.
6. Every generate-and-test loop has a retry cap, a fallback and a count of rejects.
7. Noise is not in [-1, 1]: measure the range (`PCG noise` prints it) before thresholding.
8. CA caves need a flood fill after smoothing; keep or connect regions.
9. Guarantee the critical path first, then decorate.
10. A change that alters seeded output bumps the generator version and keeps golden files for the old one.

## Step 4: prove it

Run the loop in [kb/evaluation.md](kb/evaluation.md) and report numbers, not adjectives: `PCG determinism <cmd> ...`, `PCG connect grid.txt`, `PCG keylock grid.txt` (keys before doors), `PCG path grid.txt --costs '{"~":5}'` (A* least-cost route), `PCG dmap grid.txt --sources 3,4` (Dijkstra map: farthest cell for exits, `--flee 1.2` for monster AI), `PCG chunks` (chunk order), `PCG range <gen> --seeds 200 --diversity --heatmap heat.png` (`range rooms` gives graph depth, cycles, dead ends), `PCG sheet <gen> --out sheet.png` (show it to the user). For the user's own generator, write the same three tests in their language: golden seed hashes, an invariant check over N seeds, and a metric histogram.

## Neighbours

mapwright owns world maps, cities, dungeon and battle maps with tabletop exports; fractalwright owns fractal art; ludowright decides whether and why to generate (its procgen kb); pixelwright, polywright, threewright and sfxwright own their media. Call them; never copy them.

## Maintenance

Evergreen unit, moderate tier. Lessons go to [LEARNINGS.md](LEARNINGS.md) with Trigger and Hypothesis, changes to [CHANGELOG.md](CHANGELOG.md), research to [RESEARCH.md](RESEARCH.md), test runs to [TESTS.md](TESTS.md).
