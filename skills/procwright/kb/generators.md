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
| mission | Dormans mission graph by rewriting (chain S..E, `lock` rule adds door + key leaf, `loop` rule adds a 4-cycle beside an open edge), embedded on a coarse grid, one room per node; `pcg.mission_graph(seed, length, locks, loops)` returns the graph | mission first, then space; inspect the graph |

Non-grid commands: `rooms` (Poisson rooms, Delaunay, MST plus loops; `range rooms` gives depth, cycles, dead ends), `wfc` (tiled WFC), `noise` with perlin, value, worley or simplex, `erode` (add `--thermal N` for talus slopes), `voronoi` (`--relax 2` for Lloyd-even regions), `poisson`, `lsys`, `grammar`, `markov`, `loot` (weighted drops: `--mode bag` for exact proportions, `--mode prd` for bounded droughts).

Placement on any grid: `populate grid.txt` or `populate --gen NAME` puts checkpoints `P` at even Dijkstra depths from S, treasure `$` weighted by depth and dead ends, and enemies `m` weighted by (depth/max)^`--ramp` outside a `--safe` radius, with a gap between items; only `.` is overwritten. `populate --gen NAME --range 20` reports pacing (far-third share, enemy depth p50, min enemy depth).

Checks for lock-and-key grids: `keylock` (BFS over cell and keys held; honours valves), `range` adds `locks`, `solve_steps` and `valves`.
