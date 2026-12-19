# 2026-12-18 ruin generator and weather pass, 0.14.0

- Added `pcg.weather(grid, seed, passes, strength)` and the `ruin` generator (sieve + 3 weathering passes), the grid weathering idea from rhinoc/xprite-phase.
- Dead end: crumbling on any 8-neighbour floor made diagonal-only pockets (range ruin regions p50 4). Requiring an orthogonal floor neighbour fixed it (regions 1 on 20 seeds).
- Released 0.14.0 with the unreleased trigger evals. Next: wiki for 0.14.0.
