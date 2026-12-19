# 2026-12-19 streets --lots (0.39.0)

- SKILL.md description trimmed 1036 -> 1016 chars (dropped "(shuffle bag, pity)"); trigger-7 re-run 3/3 vs 0/3.
- `streets --lots`: `pcg.street_lots` cuts lots in each block edge's frame (setback 2, tiles 2, gaps 2), accepts a lot only if all corners are inside the block, no block edge cuts it and it overlaps no earlier lot (SAT); each gets `floorplan(seed/lotK)` with row h-1 (entrance) on the street side. `pcg.lots_stats` re-projects every tile corner (inside lot, inside block), pairwise SAT, one entrance, and a setback walk from the door lands on the lot's own street segment. `--range 30 --lots`: 0 lot rule breaks, lots p50 206, min 145. Test mutates lots (flipped grid, duplicated lot, widened grid) to prove each check fires.
- Gotcha: `claude plugin eval` with two `--case` flags ran only the last one; use one glob or separate runs.
- trigger-25 eval 3/3 with, 0/3 without.
