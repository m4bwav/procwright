# 2026-12-19 prefab stitching 0.34.0

- Added `prefab` (dungeon prefab stitching: rim door sockets, 4 rotations, overlap rejection with shared walls allowed, sealed dead sockets, independent connectivity re-check). PR #64, release v0.34.0.
- Dead end: a template with an enclosed floor cell (a pillar ring `#.#` inside `###`) makes a 1-cell island and fails the one-region check; built-in templates must have no enclosed floor. `prefab_stats` catches it.
- Known weakness: if every early socket hits the border, a seed can stall at about 6 rooms (floor share min 0.05 over 20 seeds).
