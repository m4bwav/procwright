# 2026-12-19 mission valves, secrets and JSON (0.21.0)

- `mission --valves N --secrets N --json`; `pcg.mission_plan` returns (grid, graph). Default output unchanged (new RNG streams only used when the flags are set; golden kept).
- Valves need a horizontal corridor: keylock only knows `>`/`<` (dx), and `v`/`^` would clash with key/door letters. Every 4-cycle on the coarse grid has two horizontal edges, so one of the three side-path edges is always horizontal.
- Secrets are placed after embedding (graph shortcuts must join 4-adjacent cells), only inside one lock region and 3+ steps apart. Sparse at 61x33: 12 over 20 seeds with `--secrets 2`; 9 seeds shorter by 2-14 steps.
- Eval CLI reads evals/<case>/case.yaml + prompt.md + graders/, not skills/procwright/evals/evals.json; trigger-8 existed only in the JSON. Added trigger-8 and trigger-9 folders; trigger-9 (roads) 3/3.
- pcg.py VERSION was stale again (0.19.0 in 0.20.0); bumped to 0.21.0. New test `test_version_matches_plugin` pins it to plugin.json.
