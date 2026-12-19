# pcg.py generator catalog

Which `PCG` command to prototype with. Grid generators print `#`/`.` rows (plus glyphs) and take `--seed --width --height --out`; all work with `range <gen>` and `sheet <gen>`.

| Command | What it makes | Pick it for |
|---|---|---|
| cave | cellular-automata cave | organic caverns |
| bsp | BSP rooms and corridors | rectangular dungeons |
| walk | drunkard walk | winding tunnels |
| maze | perfect maze (recursive backtracker), one path between any two cells | long corridors |
| prim | perfect maze by randomized Prim | bushy mazes, many short dead ends |
| dla | diffusion-limited aggregation | branching tunnels, coral, cracks |
| spacecol | space-colonization tree | roots, veins, rivers |
| rogue | 3x3 grid of rooms, spanning tree plus one loop | classic Rogue layouts |
| sieve | polyomino room sieving: a blob cut into irregular rooms with doors | varied room shapes |
| ruin | sieve rooms after a weathering pass; `pcg.weather(grid, seed)` applies it to any grid | ruins, decay |
| lockkey | sieve rooms with S, E and up to three keyed doors A-C on the S-to-E path, keys a-c on side branches; every door a true gate | lock-and-key dungeons |
| cyclic | Dormans lock-and-key cycle: loop on a sieve tree, key a out on the loop, one-way valve `>`/`<` back toward S, E behind door A | cycles with a shortcut back |
| mission | Dormans mission graph by rewriting (chain S..E, `lock` rule adds door + key leaf, `loop` rule adds a 4-cycle beside an open edge), embedded on a coarse grid, one room per node; `pcg.mission_graph(seed, length, locks, loops, valves)` returns the graph. `--valves N` makes N loop side paths one-way (`>`/`<`, deeper room back toward S); `--secrets N` adds hidden shortcuts `%` between adjacent rooms 3+ steps apart in one lock region (never past a door; `keylock(g, secrets=False)` treats them as wall). `--json` prints graph (nodes, edges `[a, b, kind]`, rules, pos), grid and keylock result | mission first, then space; inspect the graph |
| floorplan | Building floorplan by recursive room subdivision: the footprint is split along its longer side by one-tile walls until rooms are 3-9 tiles a side (a third of splittable rooms split again for variety), one corner room may be cut for an L-shaped footprint (kept only if the rest stays connected), a random spanning tree over shared walls (union-find) puts one door `+` in each tree wall plus 1 loop door, and a front entrance `+` opens the bottom wall. `pcg._floorplan` returns rooms and doors. Range 20 seeds 61x33: one region, floor p50 0.69, 20 distinct | houses, interiors, stealth and heist maps |
| herringbone | Herringbone Wang tiles (Sean Barrett 2010): 2x1-unit bricks (unit n=6 cells) in a herringbone where unit (u, v) is horizontal when (u - v) mod 4 is 0 or 1, vertical otherwise; each shared unit edge is open or shut by a coordinate hash (60% open), so both bricks agree and the Wang constraint holds in any order or chunk; each brick takes one of 4 tile variants for its kind and 6-bit edge signature (rim walls, a door mid-edge per open edge, a room, L corridors); largest region kept. `pcg.herringbone(seed, w, h, n, variants, edge_open)`. Range 20 seeds 48x24: one region, floor p50 0.29, 20 distinct | breaks the visible grid of square Wang tiles; swap `_hbw_tile` for hand-drawn tiles keyed the same way |

Non-grid commands: `rooms` (Poisson rooms, Delaunay, MST plus loops; `range rooms` gives depth, cycles, dead ends), `wfc` (tiled WFC), `noise` with perlin, value, worley or simplex, `erode` (add `--thermal N` for talus slopes), `voronoi` (`--relax 2` for Lloyd-even regions), `poisson`, `lsys`, `grammar`, `markov`, `loot` (weighted drops: `--mode bag` for exact proportions, `--mode prd` for bounded droughts), `rhythm` (music: drum voices `name:hits[:rotation]` laid by Bjorklund's Euclidean algorithm, E(3,8) = `x..x..x.`, onsets maximally even; a melody on its own seeded Euclidean rhythm, each note lasting to the next onset, pitch a Markov walk over scale degrees (steps weighted 6, thirds 3, repeats 2, fourths/fifths 1) reflected inside `--low`..`--high`, the last note snapped to the nearest tonic; 9 scales; output JSON patterns plus notes {step, midi, note, dur}, ready to write as MIDI or feed a synth; `--range N` checks out_of_range and out_of_scale are 0 and counts tonic endings and distinct melodies: 50 seeds 4 bars give 50 distinct, all end on the tonic, step share p50 0.58, max leap 10 semitones), `quest` (Doran and Parberry 2011 quest grammar from 3,000 MMORPG quests: a motivation picks a strategy, e.g. reputation: kill enemies = `<kill> <goto> report`; nonterminals expand by rules such as `<get>` -> `<goto> <get> <goto> <subquest> exchange` and `<subquest>` -> `<goto> <quest> goto`, which nests a whole new motivation; rule 0 of each nonterminal is all-atomic and is forced at `--depth`, so every branch closes; leaves get place/NPC/item/foe targets; `--json` adds stats, `--range N` checks non_atomic is 0 and every quest is completable (give/exchange need an item held, report needs a fact learned, walked in order): 200 seeds depth 3 give 196 distinct, actions p50 5, max 40; depth 8 max 102; text it up with `grammar` per action), `galaxy` (stars on logarithmic spiral arms r = r0 e^(theta tan pitch), pitch tan 0.22, Gaussian angular spread 0.18 rad, 15% bulge; spectral class by census weights, luminosity by mass^4 (mass^3.5 x 1.4 above 2 solar); each system seeded by (seed, "system", id) alone so `--system ID` equals that star in the galaxy; orbits 0.1-0.3 AU x sqrt(L) then ratios 1.4-2.0 out to 40 AU x mass, 15% empty slots; rocky inside the frost line 2.7 AU x sqrt(L), gas giants up to 3x the frost line, ice giants and dwarfs past it; habitable = rocky in 0.95-1.37 AU x sqrt(L); `--range N` checks rule_breaks is 0 and arm_fraction (share of disc stars within 1/8 sector of an arm; uniform 0.25): 20 seeds 2 arms p50 0.969, 4 arms p50 0.717; `--out` star map PNG), `affix` (Diablo-style items from a JSON spec: rarity by weight, base by weight, an affix count from the rarity's [lo, hi], then affixes drawn by weight without replacement where each must have an untaken exclusion `group`, a free prefix/suffix slot (`max_prefix`/`max_suffix`, default 3), its `min_rarity` tier reached and a `cost` that fits the rarity's value `budget`; stat value uniform in [min, max]; item k seeded by (seed, k) so it does not move with -n; `--stats` gives rarity mix, affix-count spread, budget use p50, distinct names and the rule checks `group_clashes` and `over_budget`, both 0. Example spec `examples/affixes.json`: 1000 items seed 1 give 59% common, 2% legendary, budget use p50 0.39, 120 distinct names, 0 clashes).

Placement on any grid: `populate grid.txt` or `populate --gen NAME` puts checkpoints `P` at even Dijkstra depths from S, treasure `$` weighted by depth and dead ends, and enemies `m` weighted by (depth/max)^`--ramp` outside a `--safe` radius, with a gap between items; only `.` is overwritten. `populate --gen NAME --range 20` reports pacing (far-third share, enemy depth p50, min enemy depth). `--patrol K` gives every enemy a looped patrol of K waypoints within `--leash` steps of its post that keeps 3 steps clear of checkpoints and S (drawn `,`, routes in the JSON; `pcg.patrol` in code); with `--range` it adds loop-length and safe-zone stats.

Checks for lock-and-key grids: `keylock` (BFS over cell and keys held; honours valves), `range` adds `locks`, `solve_steps` and `valves`.

## Performance (0.18.1, seed 1, Windows, CPython 3, wall seconds incl. ~0.1 s start-up)

| generator | 256x256 | 512x512 | 1024x1024 |
|---|---|---|---|
| cave | 0.6 | 2.1 | 8.2 |
| bsp | 0.2 | 0.2 | 0.2 |
| walk | 0.3 | 0.9 | 2.7 |
| maze | 0.3 | 0.3 | 0.8 |
| prim | 0.3 | 0.3 | 1.0 |
| dla | 11.7 (was 23.4) | 45 (was 105) | 141 |
| spacecol | 5.9 (was >300) | 104 (was >300) | >300 |
| rogue | 0.2 | 0.2 | 0.2 |
| sieve | 0.2 | 0.7 | 6.9 |
| ruin | 0.5 | 1.5 | 10.3 |
| lockkey | 0.3 | 0.6 | 6.4 |
| cyclic | 0.3 | 0.7 | 6.7 |
| mission | 0.2 | 0.2 | 0.2 |

bsp, rogue and mission cap their room counts, so they stay flat. dla is a random walk per tile (budget w*h*400), inherently slow; 0.18.1 inlined its SplitMix64 step and keeps a "touches floor" byte grid. spacecol 0.18.1 keeps each attractor's nearest node and checks only new nodes each round (was every node every round). Both stay byte-identical. Past 256x256, prefer cave/walk/sieve or grow dla/spacecol at low resolution and upscale. Re-time with a loop over `python pcg.py GEN --seed 1 --width W --height H --out NUL`.

Rivers and roads on a heightmap: `roads --seed 3 --sheet map.png` makes an fBm heightmap, floods the lowest `--sea` share, drains land by priority flood (Barnes et al. 2014, so pits fill and rivers run to the sea or edge) and marks cells draining at least `--river` of the map as river `w`, carved slightly deeper. Towns `T` are Poisson-disc points on the largest landmass, joined along a Delaunay minimum spanning tree; each road `=` is an 8-connected A* with step cost length x (1 + `--slope` x rise), plus `--bridge` per river cell crossed (bridges `H`), and `--reuse` x cost on existing road so roads merge. No diagonal slipping between two river or sea cells. `roads --range 20` reports connected share, bridges, road length span, grade p50, the share of maps whose roads are flatter than straight lines between towns, and diversity; add `--sheet` for a contact sheet. Range 12 seeds 96x64: all connected, roads flatter than straight lines on every seed, 3 bridges, diversity 0.41. In code: `pcg.roads(seed, w, h, ...)` returns (grid, heights, stats). Planet-scale rivers live in `planet.py` (numpy stream power on a sphere).
