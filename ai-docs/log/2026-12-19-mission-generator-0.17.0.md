# 2026-12-19 mission generator, 0.17.0

- Wiki updated for 0.16.0: cyclic section on Commands (seed 3 41x21 sample, keylock steps 33), Versions entry, footer 0.16.0. Home.md was CRLF and the wikiwright pre-push check refused the push; converted to LF.
- SKILL.md was 7130 bytes after three new generators; the inline generator list moved to new kb/generators.md (table), SKILL.md now about 6.2 kB.
- New `mission` generator + `mission_graph` (Dormans: mission first, then space). Grid embedding needs even cycles (grids are bipartite), so the loop rule makes 4-cycles, never triangles. Locked edges are kept off loops so each lock is a bridge. Rooms inset by at most one tile on 7-tile cells; a 5-tile cell with bigger insets gave 1-wide rooms (floor share 0.04).
- range mission 20 seeds 61x33: one region, 2 locks, solve_steps p05 73 / p50 79 / p95 93, 20 distinct, diversity 0.21. 48 tests pass.
- Wiki updated for 0.17.0 (mission on Commands, Versions, footer). Released v0.17.0.
