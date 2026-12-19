# Changelog: procwright

Every change with its reason. Newest first.

## [0.2.0] · 2026-12-18
- C-20261218-2 · added to pcg.py: worley and simplex noise kinds, `chunks` (shuffled chunk order must equal the whole field), `rooms` (Poisson rooms, Bowyer-Watson Delaunay, Kruskal MST, loops added back), `keylock` (BFS over cell and keys held), `erode` (droplet hydraulic erosion), `range --diversity` and `range --heatmap` (2D expressive-range PNG). No existing seeded output moved; the new range fields appear only with their flags. Eval cases written as `evals/<id>/` directories so `claude plugin eval` finds them. 23 unit tests. README banner rendered by pcg.py (`.github/images/banner.py`). Description's mapwright clause sharpened after decoy-1 fired 1 of 3 (T-20261218-1). kb/libraries.md licences confirmed. because: HANDOFF "Next" items 1 to 4.

## [0.1.0] · 2026-12-18
- C-20261218-1 · created: SKILL.md, kb (determinism, noise and terrain, levels, WFC, placement, text, evaluation, libraries, design), pcg.py (seed, noise, poisson, cave, bsp, walk, wfc, lsys, grammar, markov, connect, range, sheet, determinism), examples, 15 unit tests. because: owner's request 2026-12-18 (plugin-backlog "Procedural generation plugin") and R-20261218-1..5.
