# HANDOFF: procwright

State 2026-12-18: 0.4.0 released (tag v0.4.0: `range rooms` graph metrics; 0.3.0 added voronoi + Lloyd, A* `path`, `erode --thermal`), installed as procwright@mark-local. 27 unit tests pass. Another session was working on terrain generation at the same time; check origin/main for its changes before touching noise, erode or terrain. Evals recorded in skills/procwright/TESTS.md (T-20261218-1). Social preview uploaded (usesCustomOpenGraphImage true). Wiki live at https://github.com/m4bwav/procwright/wiki (0.2.0; note ai-docs/notes/2026-12-18-github-wiki.md). Banner is pcg.py terrain; logo, favicon and icon are pcg.py noise.

## Next, in order
1. Run action-1 on Linux or macOS (needs the LAN Mac or a Linux box; this Windows host cannot) (`claude plugin eval . --no-publish --trust-plugin --allow-tools Bash Write --case "action-*"`) and record it.
2. Wiki pages for voronoi, path, thermal and `range rooms` (wiki still says 0.2.0).
3. First everscout scan of the `procgen` beat and the first harvest that targets procwright; fold findings into kb.

Nothing waits on Mark.
