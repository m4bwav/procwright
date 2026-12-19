# Levels, caves and dungeons

## Methods
- **Cellular automata caves** (`PCG cave`): about 45% wall, solid border, 4-5 smoothing steps of wall at >=5 of 8 neighbours, floor at <=3. Then flood fill and keep the largest region or tunnel the rest together; agents skip this and ship disconnected caves.
- **BSP** (`PCG bsp`): split until leaves reach a minimum size, a room per leaf, join sibling rooms. Always connected; looks gridded.
- **Drunkard walk** (`PCG walk`): dig until a floor share; organic, connected by construction; cap steps.
- **Maze texture** (`PCG maze` vs `PCG prim`): both are spanning trees; the recursive backtracker gives long winding corridors with few branches, randomized Prim gives many short dead ends and shorter solution paths. Compare with `range maze` and `range prim` (span_path).
- **Rogue grid** (`PCG rogue`): split the map into a 3x3 grid, one random room per cell, connect neighbouring cells by a random spanning tree plus a loop or two, L-shaped corridors (Rogue, Toy and Wichman 1980). Even coverage and guaranteed connectivity at near-zero cost; reads as samey, so vary room size, drop or merge cells, or add vaults.
- **Space colonization** (`PCG spacecol`): scattered attractors pull branch tips toward them, a tip that reaches one deletes it (Runions, Lane, Prusinkiewicz 2007, "Modeling Trees with a Space Colonization Algorithm"). Directed, root-like or river-delta trees from one source; one region by construction. Attractor density sets branchiness; O(attractors x nodes) per step, fine under ~100x100.
- **Diffusion-limited aggregation** (`PCG dla`): random walkers stick when they touch the cluster; branching coral or root-like tunnels, one region by construction. Slower than walk (walkers spawn far away); keep grids under ~100x100 or bias spawns near the cluster.
- **Rooms + graph**: scatter rooms, separate overlaps, Delaunay on centres, minimum spanning tree, add back about 15% of the other edges as loops (or only edges shorter than about 2.2x the mean tree edge). Place difficulty by BFS depth from the start. `PCG rooms --loops 0.15` prints the graph.
- **Templates (Spelunky)**: a small grid of rooms, draw the guaranteed path first, fill each room from a template typed by its openings, with random chunks inside. Side rooms may stay sealed if the player can dig in. `PCG platform --rooms 4x4 --room 10x8 --jump 3 --reach 4` builds one: path first (drops land beside the shaft, never straight through), then ledges and floor blocks, then a platformer BFS (walk, fall, jump up to `--jump`, across up to `--reach`) must reach E from S; the break room and the one before are re-rolled, then cleared to bare floor, which always passes. `--stats` re-checks from the text, `--range N` sums rule breaks and fewest jumps.
- **Mission graphs (Dormans)**: generate the lock-and-key graph first, then the space. Keys precede locks in topological order. Solvability = BFS over (position, keys held), not plain BFS (`PCG keylock grid.txt`: S start, E exit, a-z keys, A-Z doors). `PCG lockkey` generates such a map: sieve room tree, doors on the S-to-E path, keys on side branches before their doors. `PCG cyclic` adds a Dormans cycle: one extra door closes the longest loop on the start side of the lock as a one-way valve (`>`/`<`, crossed only in the arrow direction), the key sits at the loop's deep end, so the player goes out one arc and returns by the valve. `PCG mission` keeps the graph as a first-class artefact: rewrite rules (`lock`: door on a main-path edge + key leaf before it; `loop`: an even 4-cycle beside an open edge, so a grid can embed it) build the graph, backtracking embeds it on coarse cells, and graph edges are the only corridors, so locks stay bridges; if it does not fit, drop loops, then locks, then length.
- **Constrained growth** for building interiors: seed cells grow rooms rectangularly, then into L shapes.

## Guarantees
- Start connected to exit with no consumable spent (no bomb needed to finish).
- Necessary items reachable before their locks.
- Spawn not in view of enemies; early needs present in quantity inside a ring around the start, checked at the 10th percentile over seeds, not the mean (ludowright procgen 25).
- Generated entities placed at generation, from a separate record than the layout, so layout and contents test apart.

## Checks
`PCG connect grid.txt [--start x,y --goal x,y]` gives regions, largest share, path length and exits 1 when no path. Run it over every seed in a sweep.

## Seen in the field (everscout procgen scan 2026-12-18)
- Two-pass room fitting: a blueprint pass grows a large polyomino of grid cells (Delaunay, pathfinding or drunkard walk), then a sieving pass decomposes it into room-shaped smaller polyominoes by greedy recursive elimination with weighted shape choice ("The Labyrinth", Unity, https://www.reddit.com/r/Unity3D/comments/1ylnyro/ , blog https://ryancarpenterpf.dev/blog/polyomino-decomp-blog/). The first reply was the sameness complaint ("every level a labyrinth of the same elements"); the maker's answer is zones with their own rules. Candidate for a later `pcg.py` generator; checks as for `bsp`.

- Herringbone Wang tiles (Barrett): rectangular 2x1 tiles in a herringbone hide the grid that square Wang tiles show; edge colours from a coordinate hash make matching order-free. `pcg.py herringbone`.

## 3D voxel caves (voxcave.py, 0.50.0)

- 3D CA: random rock at ~50 %, then 5 steps of "rock if >= 14 of 26 neighbours are rock, stays rock at >= 13". Count neighbours with separable 3x3x3 box sums (x, then y, then z), not 26 lookups per cell. Out-of-range counts as rock so the shell closes.
- Perlin worms: walkers whose yaw and pitch change by a smoothed random turn rate (`d = 0.8 d + turn * noise`); damp pitch toward level so caves run mostly horizontal; carve a sphere per step; branches spawn from the path at half length.
- Check reachability with 6-connected flood fill (face neighbours); 26-connected counts diagonal pinholes a player cannot walk through. Raw CA leaves a few small pockets (largest region ~99 % of air); fill them (`--connect keep`) or tunnel them in (`--connect tunnel`, axis-step paths stay 6-connected).
- Look at Z slices side by side; marking air cells with rock below as "floor" shows where a player can stand.
