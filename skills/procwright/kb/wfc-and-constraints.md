# WFC and constraint solving

- **Two models** (mxgmn, MIT): overlapping (learns NxN patterns from a sample image) and simple tiled (explicit adjacency). `PCG wfc tileset.json` runs the tiled model; tileset format: `{"tiles": {"name": weight}, "adj": {"name": {"R": [...], "D": [...]}}, "glyphs": {"name": "c"}}`. Left and up rules are derived.
- **Loop**: pick the lowest-entropy cell (Shannon over weights) with a small deterministic tie-break, collapse by weight, propagate. The original restarts on contradiction; pcg.py restarts with a new sub-stream and reports how many it used. Many restarts mean the tileset is over-constrained: add a filler tile that fits everything.
- **Large maps**: Merrell's model synthesis / modify-in-blocks re-solves small blocks and avoids global contradictions.
- **Backtracking and global constraints** (path exists, counts, borders, symmetry): DeBroglie (C#, MIT) is the reference; or post-check and repair.
- **WFC does not guarantee connectivity.** Run `PCG connect` or add a path constraint.
- **MarkovJunior** (mxgmn): rewrite rules on a grid, very short programs for mazes, dungeons and buildings.
- **Hard guarantees**: answer set programming (clingo; Adam Smith's work) states the level as constraints and the solver returns only valid ones. Slower, exact.
- **Townscaper lesson** (Stalberg): the player places, WFC-like rules decorate; an irregular quad grid gives organic shapes that tiles still fit.
