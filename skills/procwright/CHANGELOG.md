# Changelog: procwright

Every change with its reason. Newest first.

## [Unreleased]

## [0.21.0] · 2026-12-19
- C-20261219-mission-rules · `mission` gains mission rules `--valves N` (rule `valve`: a loop's side path gets a one-way `>`/`<` on a horizontal corridor, from the deeper room back toward S, a Dormans valve) and `--secrets N` (hidden shortcuts `%` between rooms on 4-adjacent cells that share a lock region and sit 3+ graph steps apart, so they never bypass a door), plus `--length/--locks/--loops` and `--json` (graph nodes, edges `[a, b, kind]`, rules, cell positions, grid, keylock). New `pcg.mission_plan` returns (grid, graph); `keylock(g, secrets=False)` treats `%` as wall; `grid_metrics` reports `secrets` and `solve_steps_no_secrets`. Own RNG streams, so default mission output is unchanged (golden kept). 20 seeds 61x33 valves 2 secrets 2: 39 valves, 12 secrets, all solvable with and without secrets, every key still a true gate, 9 seeds where a secret shortens the solve (by 2-14 steps). pcg.py VERSION fixed (said 0.19.0 in 0.20.0). Trigger eval trigger-9 (rivers and roads) 3/3; evals/trigger-8 and trigger-9 case folders added (trigger-8 was only in evals.json). because: owner steering (HANDOFF Next item 3: valves and hidden shortcuts as mission rules, mission graph JSON dump; roads trigger eval).

## [0.20.0] · 2026-12-19
- C-20261219-roads · added `pcg.roads` and the `roads` command: priority-flood drainage rivers carved into an fBm heightmap, towns by Poisson disc on the largest landmass, Delaunay MST roads by slope-cost A* with bridges over rivers and road reuse; `--range N` stats and `--sheet` PNG. Existing outputs unchanged (golden kept). Tests: determinism, glyph set, 12-seed range (connected, flatter than straight lines, some bridges), slope and bridge knobs, CLI. because: owner steering (river/road carving; planet.py already does rivers on a sphere, so roads plus stdlib grid rivers).

## [0.19.0] · 2026-12-19
- C-20261219-patrol · added `pcg.patrol` and `populate --patrol K [--leash 8]`: each enemy gets a looped route of K waypoints on floor within the leash (path steps) of its post, kept 3+ steps from every checkpoint P and start S (segments route round that zone), ordered by angle round the post and joined by shortest 4-connected paths back to the post. Own RNG stream, so populate output is unchanged (golden kept). Routes drawn as `,` and listed in the JSON; `--range N --patrol K` adds loop-length stats. range 20 seeds bsp 60x30, K=3: loop length p50 20 (16-24), no static enemies, 0 safe-zone intrusions. Tests: determinism, loops close, unit steps on floor, safe zone over 20 seeds, CLI. because: owner steering (patrol routes between populate checkpoints).

## [0.18.1] · 2026-12-19
- C-20261219-perf · performance pass: timed every grid generator at 256/512/1024 (table in kb/generators.md). `spacecol` keeps each attractor's nearest node incrementally (256x256: >300 s -> 5.9 s); `dla` inlines its RNG step and tracks floor-adjacent cells (512x512: 105 s -> 45 s). Golden and seeded outputs byte-identical (checked 61x33 and 160x90 seeds 1-2 plus the golden test). because: owner steering (performance pass).

## [0.18.0] · 2026-12-19
- C-20261219-populate · added `populate` command and `pcg.populate`: encounter placement on any level grid by Dijkstra depth from S (existing S or first floor). Checkpoints P at even depth fractions, treasure $ weighted by depth x4 on dead ends, enemies m weighted (depth/max)^ramp (default 1.5) outside a safe radius (0.15), Chebyshev gap 2; only `.` overwritten. `--range N` with `--gen` reports pacing. range 20 seeds 60x30: 8 enemies and 4 treasure every seed on cave/bsp/walk/maze/sieve/lockkey/mission; enemy depth p50 0.69-0.75, far-third share p50 0.5-0.63 (ramp 0: 0.25). Tests: determinism, only floor changed, one region kept, safe radius, ramp deepens enemies vs flat, existing S kept, CLI. Golden test pins every grid generator at 48x24 seeds 1-2 and fails when a generator is added unpinned. Trigger eval trigger-8. pcg.py VERSION fixed (said 0.16.0 in 0.17.0). No existing seeded output moved. because: owner steering (patrol/encounter placement, cross-version golden test).

## [0.17.0] · 2026-12-19
- C-20261219-mission · added `mission` generator and `mission_graph` to pcg.py: Dormans mission graph by rewriting (chain S-t..t-E; `lock` rule makes a main-path edge door A/B and hangs key a/b as a leaf between the previous lock and it; `loop` rule adds an even 4-cycle beside an unlocked main-path edge), embedded on coarse 7-tile cells by backtracking (BFS order, every edge 4-adjacent), one inset room per node, one straight corridor per edge, doors at the cell boundary. Locks are bridges, so every door is a true gate. Fallback drops loops, then locks, then length when the graph does not fit. range mission 20 seeds 61x33: one region, 2 locks each, solve_steps p05 73 / p50 79 / p95 93, 20 distinct, diversity 0.21. Test: rules applied, 20 seeds solvable with keys a,b, each key a true gate, determinism, tiny grid all wall, shrink-to-fit solvable. SKILL.md trimmed (7130 -> about 6.2 kB): the per-generator list moved to new kb/generators.md. No existing seeded output moved. because: owner steering (cyclic mission graph rendered onto rooms).

## [0.16.0] · 2026-12-18
- C-20261218-cyclic · added `cyclic` generator to pcg.py: Dormans lock-and-key cycle with a one-way valve on a `sieve` room tree. E in the farthest room behind door A (last door on the S-to-E path); one extra door through a vertical wall closes the longest loop on S's side of A and is a valve `>`/`<` opening from the loop's deep end back toward S; key a in the deepest loop room. `keylock` honours valves (a valve tile is entered and left only moving in its arrow's direction); `grid_metrics`/`range` add `valves`. `_sieve` also returns the room-adjacency walls (same RNG draws). range cyclic 20 seeds 61x33: one region, 1 lock and 1 valve each, solve_steps p05 73 / p50 109 / p95 137, 20 distinct, diversity 0.39. Tests: 20 seeds solvable, unsolvable without the key, valve walled off keeps one region (a real loop), solve_steps varies, determinism; valve one-way unit test. Trigger eval trigger-7 (cyclic dungeon prompt). No existing seeded output moved. Also dropped the stale "evals unreleased" HANDOFF item (they ship here). because: owner steering, HANDOFF Next item 3.

## [0.15.0] · 2026-12-18
- C-20261218-lockkey · added `lockkey` generator to pcg.py: mission-first lock-and-key dungeon (Dormans, kb/levels.md) on a `sieve` room tree. S in a random room, E in the farthest room, up to 3 doors A-C spread along the S-to-E tree path, key a-c each placed in a room opened by the previous door but before its own, side branches first. Rooms join only by one-tile doors in a tree, so each door is a true gate. `sieve` refactored into `_sieve` (same RNG draws; sieve and ruin outputs byte-identical). `grid_metrics` and `range` gain `locks` and `solve_steps` when a grid has S and E. range lockkey 20 seeds (61x33): one region, 3 locks every seed, solve_steps p05 94 / p50 152 / p95 212, 20 distinct. Test: 20 seeds solvable, keys match doors, removing any key makes it unsolvable, determinism, metrics. No existing seeded output moved. because: owner steering, a generator concept the kb lists but pcg.py lacked.

## [0.14.0] · 2026-12-18
- C-20261218-ruin · added `weather` pass and `ruin` generator to pcg.py: phase-style grid decay after rhinoc/xprite-phase. Each pass an inner wall crumbles with chance strength% x (floor neighbours / 8), only when it touches floor orthogonally, so exposed corners go first, floor never returns to wall and no sealed pockets appear; border untouched. `ruin` = `sieve` layout + 3 passes. Registered in GENERATORS (`range ruin`, `sheet ruin`). range ruin 20 seeds: one region always, floor p50 0.42 (sieve 0.35), 20 distinct. Test: one region, floor grows, base floor kept, border intact, determinism, passes=0 identity. No existing seeded output moved. because: HANDOFF Next item 2 and owner steering toward new generator concepts.
- C-20261219-21 · five new trigger evals (trigger-4..6, decoy-2, decoy-3) covering loot, dmap/maze, erode and the fractalwright and ludowright boundaries; description now names loot tables (shuffle bag, pity) and 'streaky loot drops'. because: trigger-4 failed 0/3, the description never said loot (T-20261219-1).

## [0.13.1] · 2026-12-18
- C-20261218-sealevel · planet.py `check`: on ocean worlds mountain height is measured above sea level, not above the median (the seabed). because: the independent held-out run (seed 7) failed superearth at 7.77 km against a 5.70 km cap; measured from sea level it is 3.83 km.

## [0.13.0] · 2026-12-18
- C-20261218-19 · added `sieve` generator to pcg.py: polyomino room sieving (two-pass room fitting from "The Labyrinth", kb/levels.md). A drunkard walk grows one blob polyomino on a 4-tile coarse grid, a greedy sieve cuts it into rectangular room polyominoes (3x3 to 1x1, weighted toward larger), and a random spanning tree over room adjacency places one door per linked wall. Registered in GENERATORS so `range sieve` and `sheet sieve` work. Test proves one region over 7 seeds, floor share, determinism, all-wall output for a too-small map. No existing seeded output moved. pcg.py VERSION 0.11.0 -> 0.13.0 to match plugin.json. because: HANDOFF Next item 2.

## [0.12.0] · 2026-12-18
- C-20261218-planet · added `scripts/planet.py` (numpy/scipy/Pillow): whole-planet terrain for 8 archetypes (earthlike, superearth, moon, mars, venus, lava, deadworld, europa) with tectonic plates or stagnant lid, crater SFD N(>D)∝D^-2 with simple/complex transition ∝1/g, relief cap ∝1/g, implicit stream-power and talus erosion, globe and surface renders, height/albedo/emission/normal export, `check` command; kb/planetary-terrain.md; tests/test_planet.py (5). pcg.py unchanged. because: owner's terrain harvest request 2026-12-18 (100 sources + Hesiod), for SpaceDeckBuilder2 planets.

## [0.11.0] · 2026-12-18
- C-20261218-14 · added `prim` generator to pcg.py: perfect maze by randomized Prim (open a random frontier wall each step). Same spanning-tree guarantee as `maze`, bushier texture: many short dead ends, shorter start-exit paths (range prim: span_path p50 94 on 41x21-class maps). Registered in GENERATORS so `range prim` and `sheet prim` work. Test proves one region and exact spanning-tree floor count over 7 seeds, determinism, difference from `maze`, all-wall output for a too-small map. No existing seeded output moved. 37 unit tests. because: HANDOFF Next was blocked or taken by sibling sessions; maze texture choice (backtracker vs Prim) is a standard design lever the hub lacked.

## [0.10.0] · 2026-12-18
- C-20261218-13 · added `rogue` generator to pcg.py: classic Rogue (1980) layout, a 3x3 grid of cells with one random room each, joined by a random spanning tree (Prim over cells) plus one extra loop link, L-shaped corridors between room centres. Registered in GENERATORS so `range rogue` and `sheet rogue` work. Test proves one region over 7 seeds, floor share >= 0.1, seeded determinism, all-wall output for a too-small map. No existing seeded output moved. 36 unit tests. because: HANDOFF Next was blocked; the grid-of-rooms layout is the oldest roguelike dungeon technique and was missing from the hub.

## [0.9.2] · 2026-12-18
- C-20261218-12 · fixed `wfc`, `grammar`, `loot` and `markov` with a missing, unreadable or non-JSON input file: they printed a raw traceback; new `read_text`/`read_json` helpers exit 2 with `cannot read <kind> file ...` or `... is not valid JSON`. `range` takes no input file. No seeded output moved. 35 unit tests. because: HANDOFF Next item.

## [0.9.1] · 2026-12-18
- C-20261218-11 · fixed `dmap`, `path` and `keylock` with a missing or unreadable grid file: they printed a raw traceback; `read_grid` now takes the parser and exits 2 with `cannot read grid file ...`. No seeded output moved. 34 unit tests. because: HANDOFF Next item.

## [0.9.0] · 2026-12-18
- C-20261218-10 · added `dmap` command to pcg.py: multi-source Dijkstra map (Brogue-style) over a grid file with glyph costs; prints reachable/unreachable counts, max, mean and the farthest cell (exit or boss placement); `--flee 1.2` gives a safety map; `--out` writes base-36 distance digits. No existing seeded output moved. 33 unit tests. because: HANDOFF Next was blocked; Dijkstra maps drive roguelike AI and placement and the hub had only single-pair A*.

## [0.8.1] · 2026-12-18
- C-20261218-9 · fixed `loot --mode prd` with a table of 3+ entries: it raised a raw ValueError traceback; the CLI now exits 2 with a clean argparse error. No seeded output moved. 32 unit tests. because: bug found after 0.8.0.

## [0.8.0] · 2026-12-18
- C-20261218-8 · added `loot` command to pcg.py: weighted drops from a JSON table in three modes, `roll` (independent), `bag` (shuffle bag, exact proportions per full bag) and `prd` (pseudo-random distribution, increment C found by bisection, droughts bounded). Prints counts and longest drought per item; `--stats` drops the draw list. Fixed the stale `VERSION` string in pcg.py (was 0.5.0). No existing seeded output moved. 31 unit tests. because: HANDOFF Next was blocked; loot and drop-rate fairness is a common procgen ask with no tool in the hub.

## [0.7.0] · 2026-12-18
- C-20261218-7 · added `spacecol` generator to pcg.py: space colonization (Runions et al. 2007), attractor points pull branch tips from the bottom middle, tips remove attractors within 2 cells. Registered in GENERATORS so `range spacecol` and `sheet spacecol` work. Test proves one region, floor share >= 0.1, seeded determinism. No existing seeded output moved. 30 unit tests. because: HANDOFF Next was blocked; space colonization is the standard branching-tree technique missing from the hub.

## [0.6.0] · 2026-12-18
- C-20261218-6 · added `dla` generator to pcg.py: diffusion-limited aggregation (walkers stick on touching the cluster, 30% floor share), registered in GENERATORS so `range dla` and `sheet dla` work. Test proves one region, floor share >= 0.2, seeded determinism. No existing seeded output moved. 29 unit tests. because: HANDOFF Next was blocked; DLA was a missing classic branching-structure technique.

## [0.5.0] · 2026-12-18
- C-20261218-5 · added `maze` generator to pcg.py: perfect maze by iterative recursive backtracker (cells on odd coordinates), registered in GENERATORS so `range maze` and `sheet maze` work. Test proves a spanning tree (one region, edges = cells - 1). No existing seeded output moved. 28 unit tests. because: HANDOFF Next was blocked; mazes were a missing classic level technique.

## [0.4.0] · 2026-12-18
- C-20261218-4 · added `range rooms` to pcg.py: per seed rooms, edges, cycles, depth (graph diameter in hops), dead ends and mean degree, with `--radius`, `--loops`, CSV and heatmap (defaults x=rooms, y=depth). New `room_metrics` function. No existing seeded output moved. 27 unit tests. because: HANDOFF "Next" item 2.

## [0.3.0] · 2026-12-18
- C-20261218-3 · added to pcg.py: `voronoi` (nearest-site regions, `--relax` Lloyd steps, area CV stat, PNG), `path` (A* with per-glyph costs, null blocks), `erode --thermal N --talus T` (mass-conserving thermal erosion after the droplets). No existing seeded output moved; the thermal field appears only with its flag. README now lists the 0.2.0 and 0.3.0 commands. 26 unit tests. because: HANDOFF "Next" item 2 and the README gap.

## [0.2.0] · 2026-12-18
- C-20261218-2 · added to pcg.py: worley and simplex noise kinds, `chunks` (shuffled chunk order must equal the whole field), `rooms` (Poisson rooms, Bowyer-Watson Delaunay, Kruskal MST, loops added back), `keylock` (BFS over cell and keys held), `erode` (droplet hydraulic erosion), `range --diversity` and `range --heatmap` (2D expressive-range PNG). No existing seeded output moved; the new range fields appear only with their flags. Eval cases written as `evals/<id>/` directories so `claude plugin eval` finds them. 23 unit tests. README banner rendered by pcg.py (`.github/images/banner.py`). Description's mapwright clause sharpened after decoy-1 fired 1 of 3 (T-20261218-1). kb/libraries.md licences confirmed. because: HANDOFF "Next" items 1 to 4.

## [0.1.0] · 2026-12-18
- C-20261218-1 · created: SKILL.md, kb (determinism, noise and terrain, levels, WFC, placement, text, evaluation, libraries, design), pcg.py (seed, noise, poisson, cave, bsp, walk, wfc, lsys, grammar, markov, connect, range, sheet, determinism), examples, 15 unit tests. because: owner's request 2026-12-18 (plugin-backlog "Procedural generation plugin") and R-20261218-1..5.
