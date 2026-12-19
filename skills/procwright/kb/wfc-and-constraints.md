# WFC and constraint solving

- **Two models** (mxgmn, MIT): overlapping (learns NxN patterns from a sample image) and simple tiled (explicit adjacency). `PCG wfc tileset.json` runs the tiled model; tileset format: `{"tiles": {"name": weight}, "adj": {"name": {"R": [...], "D": [...]}}, "glyphs": {"name": "c"}}`. Left and up rules are derived.
- **Loop**: pick the lowest-entropy cell (Shannon over weights) with a small deterministic tie-break, collapse by weight, propagate. The original restarts on contradiction; pcg.py restarts with a new sub-stream and reports how many it used. Many restarts mean the tileset is over-constrained: add a filler tile that fits everything.
- **Large maps**: Merrell's model synthesis / modify-in-blocks re-solves small blocks and avoids global contradictions.
- **Backtracking and global constraints** (path exists, counts, borders, symmetry): DeBroglie (C#, MIT) is the reference; or post-check and repair.
- **WFC does not guarantee connectivity.** Run `PCG connect` or add a path constraint.
- **MarkovJunior** (mxgmn): rewrite rules on a grid, very short programs for mazes, dungeons and buildings.
- **Hard guarantees**: answer set programming (clingo; Adam Smith's work) states the level as constraints and the solver returns only valid ones. Slower, exact.
- **Townscaper lesson** (Stalberg): the player places, WFC-like rules decorate; an irregular quad grid gives organic shapes that tiles still fit.

## Recent work (scan 2026-12-18)

- CG-WFC (GAS 2026 workshop, ETS Montreal): cyclic-graph generation for the macro layout (loops, lock-and-key cycles) with WFC filling each room. The same split procwright already offers: `rooms`/`keylock` or `rogue` for the graph, `wfc` per room. Only the abstract was readable. https://pure.etsmtl.ca/en/publications/cg-wfc-a-hybrid-cyclic-graph-amp-wfc-method-for-designer-guided-a/
- Room-archetype WFC dungeons (University of Malta dissertation, 2026): WFC over room archetypes plus a validation pass that rejects disconnected results; style presets (corridor, branchy, vertical) checked over 180 dungeons. Student-scale, but it is the pattern to recommend: generate, validate connectivity, reroll. https://www.um.edu.mt/library/oar/handle/123456789/150297
- Nested WFC (N-WFC, arXiv 2509.09919) splits large grids into nested subproblems for scale; reach for it before a huge single WFC grid.
