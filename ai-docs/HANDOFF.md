# HANDOFF: procwright

State 2026-12-18: 0.9.2 released (fix: `wfc`, `grammar`, `loot`, `markov` give a clean CLI error for a missing or non-JSON input file; 35 tests). Before that 0.9.1 released (fix: `dmap`, `path`, `keylock` give a clean CLI error for a missing grid file; 34 tests). Before that 0.9.0 released (`dmap` command: multi-source Dijkstra map, farthest cell, flee map; 33 tests; wiki not yet updated for it). Before that 0.8.1 released (fix: `loot --mode prd` with 3+ entries gives a clean CLI error; 32 tests). Before that 0.8.0 released (`loot` command: weighted roll, shuffle bag, pseudo-random distribution; 31 tests; wiki updated for it). Before that 0.7.0 released (`spacecol` generator, space colonization tree; 30 tests). Before that 0.6.0 (`dla` generator, diffusion-limited aggregation; 29 tests). Before that 0.5.0 (`maze` generator, perfect maze, works with range/sheet; 28 tests). Before that 0.4.0 (tag v0.4.0: `range rooms` graph metrics; 0.3.0 added voronoi + Lloyd, A* `path`, `erode --thermal`), installed as procwright@mark-local.  Another session was working on terrain generation at the same time; check origin/main for its changes before touching noise, erode or terrain. Evals recorded in skills/procwright/TESTS.md (T-20261218-1). Social preview uploaded (usesCustomOpenGraphImage true). Wiki live at https://github.com/m4bwav/procwright/wiki (0.8.0: loot added; 0.7.0: maze, dla, spacecol; 0.4.0 added voronoi, path, erode --thermal, range rooms; note ai-docs/notes/2026-12-18-github-wiki.md). Banner is pcg.py terrain; logo, favicon and icon are pcg.py noise.

## Next, in order
1. Run action-1 on Linux or macOS (needs the LAN Mac or a Linux box; this Windows host cannot) (`claude plugin eval . --no-publish --trust-plugin --allow-tools Bash Write --case "action-*"`) and record it.
2. First everscout scan of the `procgen` beat and the first harvest that targets procwright; fold findings into kb.

3. Wiki: note the clean input-file errors (0.9.1, 0.9.2) and check the dmap page is live.

Nothing waits on Mark.
